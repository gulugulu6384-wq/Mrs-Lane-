import io
import json
import sqlite3
import unittest
from unittest.mock import patch

import server
from server import (
    FUEL_RATE_DEFAULTS,
    _read_currency_rates,
    _validated_currency_rates,
    _validated_fuel_rates,
    calculate_dhl_quote,
    calculate_maersk_air_quote,
    calculate_maersk_ocean_quote,
    calculate_maersk_ocean_route,
    calculate_quote,
    calculate_tnt_quote,
    dhl_fuel_rate,
    find_lanes,
    find_lanes_by_zone,
    find_maersk_air_lanes_by_zone,
    find_maersk_air_lanes,
    find_maersk_ocean_routes,
    find_tnt_lanes,
    _zone_finder_matches,
)


def make_snapshot():
    return {
        "zones": {
            "IT|70056": "000ITF47",
            "IT|70057": "000ITF47",
            "IT|74121": "000ITF43",
            "IT|74122": "000ITF43",
        },
        "lanes": [
            {
                "id": "100",
                "fromCountry": "IT",
                "fromPostal": "70056",
                "fromZone": "000ITF47",
                "toCountry": "IT",
                "toPostal": "74121",
                "toZone": "000ITF43",
                "status": "Active",
            },
            {
                "id": "101",
                "fromCountry": "IT",
                "fromPostal": "70000",
                "fromZone": "000ITF47",
                "toCountry": "IT",
                "toPostal": "74100",
                "toZone": "000ITF43",
                "status": "Active",
            },
            {
                "id": "102",
                "fromCountry": "IT",
                "fromPostal": "70056",
                "fromZone": "000ITF47",
                "toCountry": "IT",
                "toPostal": "74121",
                "toZone": "000ITF43",
                "status": "Inactive",
            },
        ],
    }


class ZoneFinderTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.execute(
            """CREATE TABLE zone_postcodes (
                source_row INTEGER PRIMARY KEY,
                country TEXT NOT NULL,
                postal_from TEXT NOT NULL,
                postal_to TEXT NOT NULL,
                active_zone TEXT NOT NULL,
                description TEXT NOT NULL,
                existing_power_zone TEXT NOT NULL,
                id_zone TEXT NOT NULL,
                postal_type TEXT NOT NULL
            )"""
        )
        self.connection.executemany(
            """INSERT INTO zone_postcodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (3, "GB", "AA", "AZ", "000GB-A", "Alpha", "POWER-A", "ID-A", "ISO"),
                (4, "GB", "AB", "AB", "000GB-B", "Beta", "POWER-B", "ID-B", "NUTS2"),
                (5, "US", "AA", "ZZ", "000US-A", "Other country", "", "ID-US", "ISO"),
            ],
        )

    def tearDown(self):
        self.connection.close()

    def test_returns_all_case_insensitive_inclusive_range_matches_in_excel_order(self):
        matches = _zone_finder_matches(self.connection, "gb", "ab")

        self.assertEqual([match["activeZone"] for match in matches], ["000GB-A", "000GB-B"])
        self.assertEqual(matches[0]["postalFrom"], "AA")
        self.assertEqual(matches[0]["postalTo"], "AZ")
        self.assertEqual(matches[1]["type"], "NUTS2")

    def test_returns_no_match_outside_country_range(self):
        self.assertEqual(_zone_finder_matches(self.connection, "GB", "ZZ"), [])


class FindLanesTests(unittest.TestCase):
    def test_prefers_exact_postcode_match(self):
        result = find_lanes(make_snapshot(), "it", "70056", "IT", "74121")
        self.assertEqual(result["matchType"], "postal")
        self.assertEqual([lane["id"] for lane in result["lanes"]], ["100"])

    def test_uses_zone_matches_when_exact_postcodes_are_absent(self):
        result = find_lanes(make_snapshot(), "IT", "70057", "IT", "74122")
        self.assertEqual(result["matchType"], "zone")
        self.assertEqual([lane["id"] for lane in result["lanes"]], ["100", "101"])


    def test_active_only_search_can_fall_back_to_active_zone_lanes(self):
        snapshot = make_snapshot()
        snapshot["lanes"] = [snapshot["lanes"][2]]
        result = find_lanes(snapshot, "IT", "70056", "IT", "74121")
        self.assertEqual(result["matchType"], "none")
        self.assertEqual(result["lanes"], [])

    def test_include_inactive_returns_exact_inactive_lane(self):
        snapshot = make_snapshot()
        snapshot["lanes"] = [snapshot["lanes"][2]]
        result = find_lanes(snapshot, "IT", "70056", "IT", "74121", include_inactive=True)
        self.assertEqual(result["matchType"], "postal")
        self.assertEqual([lane["id"] for lane in result["lanes"]], ["102"])

    def test_unknown_postcode_has_no_match(self):
        result = find_lanes(make_snapshot(), "IT", "99999", "IT", "88888")
        self.assertEqual(result["matchType"], "none")
        self.assertEqual(result["lanes"], [])


class ZoneLaneSearchTests(unittest.TestCase):
    def test_dsv_zone_search_matches_both_zones_and_filters_inactive_lanes(self):
        snapshot = {
            "lanes": [
                {"id": "active", "fromZone": " A ", "toZone": "B", "status": "Active"},
                {"id": "inactive", "fromZone": "A", "toZone": "B", "status": "Inactive"},
                {"id": "wrong-destination", "fromZone": "A", "toZone": "C", "status": "Active"},
            ],
        }

        result = find_lanes_by_zone(snapshot, "a", " b ")

        self.assertEqual([lane["id"] for lane in result["lanes"]], ["active"])
        self.assertEqual(result["originZone"], "a")
        self.assertEqual(result["destinationZone"], "b")
        self.assertEqual(
            [lane["id"] for lane in find_lanes_by_zone(snapshot, "A", "B", True)["lanes"]],
            ["active", "inactive"],
        )

    def test_maersk_air_zone_search_matches_zone_pair_and_service(self):
        snapshot = {
            "lanes": [
                {"id": "air", "fromZone": "A", "toZone": "B", "service": "Standard"},
                {"id": "other-service", "fromZone": "A", "toZone": "B", "service": "Express"},
                {"id": "other-zone", "fromZone": "A", "toZone": "C", "service": "Standard"},
            ],
        }

        result = find_maersk_air_lanes_by_zone(snapshot, "a", "b", "standard")

        self.assertEqual([lane["id"] for lane in result["lanes"]], ["air"])

    def test_maersk_ocean_zone_search_returns_routes_between_entered_zones(self):
        snapshot = {
            "zones": {},
            "lanes": [{
                "id": "ocean", "service": "LCL", "status": "Yes",
                "fromZone": "A", "toZone": "B", "fromPort": "AAA", "toPort": "BBB",
            }],
        }

        result = find_maersk_ocean_routes(
            snapshot, "", "", "", "", "LCL", from_zone="a", to_zone="b"
        )

        self.assertEqual(result["matchType"], "zone")
        self.assertEqual([[lane["id"] for lane in route] for route in result["routes"]], [["ocean"]])


class CalculateQuoteTests(unittest.TestCase):
    def test_chargeable_weight_matches_workbook_formula(self):
        lane = {
            "currency": "EUR",
            "fields": [
                {"label": "Minimum", "value": "20"},
                {"label": "<1500 Kg", "value": "12"},
                {"label": "FTL, incl 2 hrs free loading/unloading", "value": "200"},
                {"label": "Fuel surcharge 01/MAY/2025", "value": "0.1"},
                {"label": "MAUT %", "value": "0.05"},
                {"label": "ETS % Trucking (Surcharge)", "value": "0.01"},
                {"label": "(Export) Custom Fee (incl 10 lines)", "value": "3"},
            ],
        }

        quote = calculate_quote(lane, 100, 0.6, 3.12)

        self.assertEqual(quote["chargeableWeight"], 1110)
        self.assertAlmostEqual(quote["loadingEquivalent"], 199.8)
        self.assertAlmostEqual(quote["volumeEquivalent"], 1038.96)
        self.assertAlmostEqual(quote["ltl"]["freight"], 133.2)
        self.assertAlmostEqual(quote["ltl"]["fuel"], 13.32)
        self.assertAlmostEqual(quote["ltl"]["total"], 157.512)
        self.assertAlmostEqual(quote["ftl"]["fuel"], 20)
        self.assertAlmostEqual(quote["ftl"]["total"], 235)

    def test_zero_chargeable_weight_has_zero_ltl_freight(self):
        quote = calculate_quote({"fields": []}, 0, 0, 0)
        self.assertEqual(quote["chargeableWeight"], 0)
        self.assertEqual(quote["ltl"]["freight"], 0)


class FuelRateTests(unittest.TestCase):
    def test_accepts_complete_weekly_rate_matrix(self):
        result = _validated_fuel_rates({"weekOf": "2026-10-05", "rates": FUEL_RATE_DEFAULTS})
        self.assertEqual(result["weekOf"], "2026-10-05")
        self.assertEqual(result["rates"], FUEL_RATE_DEFAULTS)

    def test_rejects_rates_outside_percentage_range(self):
        rates = {**FUEL_RATE_DEFAULTS, "eu": 101}
        with self.assertRaisesRegex(ValueError, "between 0 and 100"):
            _validated_fuel_rates({"weekOf": "2026-10-05", "rates": rates})

    def test_rejects_incomplete_matrix(self):
        rates = dict(FUEL_RATE_DEFAULTS)
        del rates["eu"]
        with self.assertRaisesRegex(ValueError, "every fuel-rate region"):
            _validated_fuel_rates({"weekOf": "2026-10-05", "rates": rates})


class CurrencyRateTests(unittest.TestCase):
    def setUp(self):
        self.cached_rates = server.CURRENCY_RATES_CACHE
        self.cache_expires = server.CURRENCY_RATES_CACHE_EXPIRES
        server.CURRENCY_RATES_CACHE = None
        server.CURRENCY_RATES_CACHE_EXPIRES = 0

    def tearDown(self):
        server.CURRENCY_RATES_CACHE = self.cached_rates
        server.CURRENCY_RATES_CACHE_EXPIRES = self.cache_expires

    def test_accepts_complete_usd_reference_rates(self):
        payload = {
            "result": "success",
            "base_code": "USD",
            "rates": {"USD": 1, "INR": 92.3, "EUR": 0.91},
            "time_last_update_utc": "Thu, 26 Nov 2026 00:02:31 +0000",
            "time_next_update_utc": "Fri, 27 Nov 2026 00:25:01 +0000",
        }

        result = _validated_currency_rates(payload)

        self.assertEqual(result["base"], "USD")
        self.assertEqual(result["rates"]["INR"], 92.3)
        self.assertEqual(result["updatedAt"], payload["time_last_update_utc"])

    @patch("server.urlopen")
    def test_reads_and_caches_reference_rates(self, mock_urlopen):
        payload = {
            "result": "success",
            "base_code": "USD",
            "rates": {"USD": 1, "INR": 92.3},
            "time_last_update_utc": "Thu, 26 Nov 2026 00:02:31 +0000",
            "time_next_update_utc": "Fri, 27 Nov 2026 00:25:01 +0000",
            "time_next_update_unix": 2_000_000_000,
        }
        mock_urlopen.return_value = io.BytesIO(json.dumps(payload).encode("utf-8"))

        first = _read_currency_rates()
        second = _read_currency_rates()

        self.assertEqual(first, second)
        mock_urlopen.assert_called_once()

    def test_rejects_incomplete_or_invalid_usd_rates(self):
        payload = {
            "result": "success",
            "base_code": "USD",
            "rates": {"USD": 1, "INR": 0},
            "time_last_update_utc": "Thu, 26 Nov 2026 00:02:31 +0000",
            "time_next_update_utc": "Fri, 27 Nov 2026 00:25:01 +0000",
        }

        with self.assertRaisesRegex(ValueError, "invalid rate"):
            _validated_currency_rates(payload)


class TntLaneTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {
            "rateWeights": [0.5, 1.0, 13.0, 1000.0],
            "lanes": [
                {
                    "id": "400000",
                    "laneKey": "DK-DE-Cost Sensitive",
                    "fromCountry": "DK",
                    "toCountry": "DE",
                    "service": "Cost Sensitive",
                    "currency": "EUR",
                    "rates": ["1", "2", "13.67", "100"],
                    "fields": [{"label": "Fuel Surcharge * (TNT index)", "value": "0.255"}],
                },
                {
                    "id": "400001",
                    "laneKey": "DK-DE-Time Sensitive",
                    "fromCountry": "DK",
                    "toCountry": "DE",
                    "service": "Time Sensitive",
                    "currency": "EUR",
                    "rates": ["1", "2", "21.46", "100"],
                    "fields": [{"label": "Fuel Surcharge * (TNT index)", "value": "0.255"}],
                },
            ],
        }

    def test_country_and_service_selects_tnt_lane(self):
        result = find_tnt_lanes(self.snapshot, "dk", "de", "Cost Sensitive")
        self.assertEqual(result["matchType"], "country")
        self.assertEqual([lane["id"] for lane in result["lanes"]], ["400000"])

    def test_volume_chargeable_weight_includes_tnt_fuel(self):
        lane = self.snapshot["lanes"][0]
        quote = calculate_tnt_quote(lane, self.snapshot["rateWeights"], 4, 0.052)
        self.assertEqual(quote["chargeableWeight"], 13)
        self.assertAlmostEqual(quote["freight"], 13.67)
        self.assertAlmostEqual(quote["fuel"], 3.48585)
        self.assertAlmostEqual(quote["total"], 17.15585)

    def test_over_1000_kg_uses_lane_addon_rate(self):
        lane = {
            "currency": "EUR",
            "rates": ["2", "10"],
            "fields": [
                {"label": "Fuel Surcharge * (TNT index)", "value": "0.1"},
                {"label": "Addon per 1.0 kg > 1000 kg", "value": "3.2"},
            ],
        }
        quote = calculate_tnt_quote(lane, [0.5, 1000.0], 1000.2, 0)
        self.assertAlmostEqual(quote["freight"], 13.2)
        self.assertAlmostEqual(quote["fuel"], 1.32)
        self.assertAlmostEqual(quote["total"], 14.52)


class MaerskAirQuoteTests(unittest.TestCase):
    def test_prefers_exact_maersk_postcodes(self):
        snapshot = {
            "lanes": [
                {
                    "id": "1",
                    "fromCountry": "IT",
                    "fromPostal": "12038",
                    "toCountry": "IN",
                    "toPostal": "382220",
                    "service": "Time Sensitive",
                },
                {
                    "id": "2",
                    "fromCountry": "IT",
                    "fromPostal": "12083",
                    "toCountry": "IN",
                    "toPostal": "380001",
                    "service": "Time Sensitive",
                },
            ]
        }
        result = find_maersk_air_lanes(
            snapshot, "IT", "IN", "Time Sensitive", "12038", "382220"
        )
        self.assertEqual(result["matchType"], "postal")
        self.assertEqual([lane["id"] for lane in result["lanes"]], ["1"])

    def test_maersk_postcode_falls_back_to_country_match(self):
        snapshot = {
            "lanes": [
                {
                    "id": "1",
                    "fromCountry": "IT",
                    "fromPostal": "12038",
                    "toCountry": "IN",
                    "toPostal": "382220",
                    "service": "Time Sensitive",
                }
            ]
        }
        result = find_maersk_air_lanes(
            snapshot, "IT", "IN", "Time Sensitive", "99999", "99999"
        )
        self.assertEqual(result["matchType"], "country")
        self.assertEqual([lane["id"] for lane in result["lanes"]], ["1"])

    def test_matches_sample_maersk_air_breakdown(self):
        lane = {
            "currency": "USD",
            "preMinimum": "11",
            "preRates": ["0.1"] * 11,
            "preFuel": "0",
            "preHandling": "0.1",
            "preDocuments": "7",
            "preCustoms": "15",
            "preExtraEntry": "0",
            "preEns": "7",
            "mainMinimum": "15",
            "mainRates": ["2.32"] * 11,
            "mainFuel": "0.31392",
            "screening": "0.08",
            "onMinimum": "51",
            "onRates": ["0.07"] * 11,
            "onFuel": "0.07",
            "onHandling": "0.09",
            "customsClearance": "50",
            "waitingTime": "20",
            "bondedTruck": "7",
            "dgrFee": "133",
        }
        quote = calculate_maersk_air_quote(lane, 31, 0.168)
        self.assertEqual(quote["chargeableWeight"], 31)
        self.assertAlmostEqual(quote["pre"]["total"], 43.1)
        self.assertAlmostEqual(quote["main"]["total"], 27.21152)
        self.assertAlmostEqual(quote["on"]["freight"], 51)
        self.assertAlmostEqual(quote["on"]["total"], 105.96)
        self.assertAlmostEqual(quote["total"], 176.27152)

    def test_maersk_sample_matches_workbook_section_totals_without_optional_fees(self):
        lane = {
            "currency": "USD",
            "preMinimum": "39",
            "preRates": ["0.06"] * 11,
            "preFuel": "0",
            "preHandling": "0.03",
            "preDocuments": "5.6",
            "preCustoms": "35",
            "preExtraEntry": "2",
            "preEns": "3.5",
            "mainMinimum": "108",
            "mainRates": ["4.6"] * 11,
            "mainFuel": "2.5",
            "screening": "0.04",
            "onMinimum": "43",
            "onRates": ["0.13"] * 11,
            "onFuel": "0",
            "onHandling": "0.09",
            "scmFee": "250",
            "customsClearance": "65",
            "extraEntry": "5",
            "waitingTime": "20",
            "bondedTruck": "45.5",
            "dgrFee": "133",
            "slotPickup": "10",
            "slotDelivery": "15",
        }
        quote = calculate_maersk_air_quote(lane, 10, 0.25)
        self.assertAlmostEqual(quote["pre"]["total"], 84.36)
        self.assertAlmostEqual(quote["main"]["total"], 214.68)
        self.assertAlmostEqual(quote["on"]["total"], 361.78)
        self.assertAlmostEqual(quote["total"], 660.82)

    def test_maersk_air_fuel_and_screening_use_chargeable_weight(self):
        lane = {
            "mainMinimum": "85",
            "mainRates": ["1"] * 11,
            "mainFuel": "0.38776",
            "screening": "0.11",
        }
        quote = calculate_maersk_air_quote(lane, 10, 0.25)
        self.assertEqual(quote["chargeableWeight"], 42)
        self.assertEqual(quote["main"]["freight"], 85)
        self.assertAlmostEqual(quote["main"]["fuel"], 16.28592)
        self.assertAlmostEqual(quote["main"]["screening"], 4.62)
        self.assertAlmostEqual(quote["main"]["total"], 105.90592)

    def test_volume_can_set_maersk_chargeable_weight(self):
        lane = {
            "currency": "USD",
            "preMinimum": "11",
            "preRates": ["0.1"] * 11,
            "preFuel": "0",
            "preHandling": "0",
            "preDocuments": "0",
            "preCustoms": "0",
            "preExtraEntry": "0",
            "preEns": "0",
            "mainMinimum": "15",
            "mainRates": ["2"] * 11,
            "mainFuel": "0",
            "screening": "0",
            "onMinimum": "51",
            "onRates": ["0.07"] * 11,
            "onFuel": "0",
            "onHandling": "0",
            "customsClearance": "0",
            "waitingTime": "0",
            "bondedTruck": "0",
            "dgrFee": "0",
        }
        quote = calculate_maersk_air_quote(lane, 31, 0.252)
        self.assertEqual(quote["volumeEquivalent"], 42)
        self.assertEqual(quote["chargeableWeight"], 42)


class MaerskOceanQuoteTests(unittest.TestCase):
    def test_lcl_sample_matches_workbook_calculator(self):
        lane = {
            "id": "800092",
            "laneKey": "000CL-RM0000DE93LCL",
            "service": "LCL",
            "fromZone": "000CL-RM",
            "toZone": "0000DE93",
            "toRegion": "NCE",
            "toCountry": "DE",
            "toCity": "Hodenhagen",
            "toPostal": "29693",
            "toPort": "DEHAM",
            "currency": "USD",
            "prePickupMin": "150",
            "prePickupRate": "45",
            "preFuelRate": "0.13",
            "preTHC": "0",
            "exportCustoms": "0",
            "exportExtraEntry": "0",
            "vgm": "10",
            "weighing": "10",
            "preHandling": "45",
            "mainFreightMin": "50",
            "mainFreightRate": "50",
            "lowSulfur": "5",
            "baf": "0",
            "ets": "5",
            "importService": "0",
            "billOfLading": "0",
            "scm": "250",
            "onDeliveryMin": "40",
            "onDeliveryRate": "37",
            "onFuelRate": "0.065",
            "onTHC": "28",
            "customsClearance": "75",
            "importExtraEntry": "5",
            "onHandling": "17",
        }

        quote = calculate_maersk_ocean_quote(lane, "LCL", 1052, 4.59)

        self.assertEqual(quote["chargeableCBM"], 4.59)
        self.assertAlmostEqual(quote["pre"]["total"], 298.4015)
        self.assertAlmostEqual(quote["main"]["total"], 525.4)
        self.assertAlmostEqual(quote["on"]["total"], 401.38895)
        self.assertAlmostEqual(quote["total"], 1225.19045)
        route = calculate_maersk_ocean_route([lane], "LCL", 1052, 4.59)
        self.assertEqual(route["quote"]["cargoWeight"], 1052)
        self.assertEqual(route["quote"]["volume"], 4.59)
        self.assertAlmostEqual(route["quote"]["total"], 1225.19045)

    def test_fcl_sample_matches_both_workbook_leg_totals(self):
        first_leg = {
            "id": "702564",
            "service": "FCL",
            "equipmentType": "40HC",
            "prePickupRate": "667",
            "preFuelRate": "0.07475",
            "preTHC": "151",
            "exportCustoms": "15",
            "exportExtraEntry": "2",
            "vgm": "22",
            "weighing": "36",
            "preHandling": "0",
            "mainFreightRate": "133",
            "lowSulfur": "25",
            "baf": "399",
            "ets": "114",
            "importService": "37",
            "billOfLading": "10",
            "scm": "250",
            "onDeliveryRate": "600",
            "onFuelRate": "0",
            "onTHC": "195",
            "customsClearance": "110",
            "importExtraEntry": "5",
            "onHandling": "0",
        }
        second_leg = {
            **first_leg,
            "id": "503052",
            "prePickupRate": "650",
            "preFuelRate": "0",
            "preTHC": "323",
            "exportCustoms": "110",
            "weighing": "70",
            "mainFreightRate": "1904",
            "lowSulfur": "0",
            "baf": "570",
            "ets": "0",
            "importService": "182",
            "billOfLading": "180",
            "onDeliveryRate": "775",
            "onFuelRate": "0.065",
            "onTHC": "248",
            "customsClearance": "65",
        }

        first_quote = calculate_maersk_ocean_quote(first_leg, "FCL")
        second_quote = calculate_maersk_ocean_quote(second_leg, "FCL")

        self.assertAlmostEqual(first_quote["pre"]["total"], 940.85825)
        self.assertAlmostEqual(first_quote["main"]["total"], 968)
        self.assertAlmostEqual(first_quote["on"]["total"], 905)
        self.assertAlmostEqual(first_quote["total"], 2813.85825)
        self.assertAlmostEqual(second_quote["pre"]["total"], 1175)
        self.assertAlmostEqual(second_quote["main"]["total"], 3086)
        self.assertAlmostEqual(second_quote["on"]["total"], 1138.375)
        self.assertAlmostEqual(second_quote["total"], 5399.375)

    def test_customs_lines_add_fees_only_after_the_first_ten(self):
        lane = {
            "equipmentType": "40HC",
            "exportExtraEntry": "2",
            "importExtraEntry": "5",
        }

        quote = calculate_maersk_ocean_quote(lane, "FCL", customs_lines=12)

        self.assertEqual(quote["pre"]["extraEntries"], 4)
        self.assertEqual(quote["on"]["extraEntries"], 10)

    def test_fcl_route_joins_matching_port_codes_and_returns_shortest_paths(self):
        snapshot = {
            "zones": {},
            "lanes": [
                {
                    "id": "702564", "service": "FCL", "equipmentType": "40HC", "status": "Yes",
                    "fromCountry": "DK", "fromPostal": "7100", "fromZone": "DK01",
                    "toCountry": "TW", "toPostal": "43401", "toZone": "TW01",
                    "fromPort": "DKAAR", "toPort": "TWTAI",
                },
                {
                    "id": "503052", "service": "FCL", "equipmentType": "40HC", "status": "Yes",
                    "fromCountry": "TW", "fromPostal": "435210", "fromZone": "TW01",
                    "toCountry": "DE", "toPostal": "29693", "toZone": "DE01",
                    "fromPort": "TWTAI", "toPort": "DEBRV",
                },
                {
                    "id": "longer", "service": "FCL", "equipmentType": "40HC", "status": "Yes",
                    "fromCountry": "TW", "fromPostal": "435210", "fromZone": "TW01",
                    "toCountry": "DE", "toPostal": "29693", "toZone": "DE01",
                    "fromPort": "TWTAI", "toPort": "DEHAM",
                },
                {
                    "id": "inactive", "service": "FCL", "equipmentType": "40HC", "status": "No",
                    "fromCountry": "TW", "fromPostal": "435210", "fromZone": "TW01",
                    "toCountry": "DE", "toPostal": "29693", "toZone": "DE01",
                    "fromPort": "TWTAI", "toPort": "DEBRV",
                },
            ],
        }

        result = find_maersk_ocean_routes(snapshot, "DK", "7100", "DE", "29693", "FCL", "40HC")

        self.assertEqual(result["matchType"], "postal")
        self.assertEqual([[lane["id"] for lane in route] for route in result["routes"]], [
            ["702564", "503052"],
            ["702564", "longer"],
        ])
        quote = calculate_maersk_ocean_route(result["routes"][0], "FCL")
        self.assertEqual([lane["id"] for lane in quote["legs"]], ["702564", "503052"])

    def test_zone_match_is_used_when_no_exact_route_exists(self):
        snapshot = {
            "zones": {"DK|7100": "DK01", "DE|29693": "DE01"},
            "lanes": [{
                "id": "zone-lane", "service": "LCL", "status": "Yes",
                "fromCountry": "DK", "fromPostal": "7000", "fromZone": "DK01",
                "toCountry": "DE", "toPostal": "29000", "toZone": "DE01",
                "fromPort": "DKAAR", "toPort": "DEBRV",
            }],
        }

        result = find_maersk_ocean_routes(snapshot, "DK", "7100", "DE", "29693", "LCL")

        self.assertEqual(result["matchType"], "zone")
        self.assertEqual([lane["id"] for lane in result["routes"][0]], ["zone-lane"])


class DhlLaneTests(unittest.TestCase):
    def test_quote_uses_weight_break_customs_and_weekly_fuel_rate(self):
        lane = {
            "currency": "EUR",
            "rates": ["20", "18", "14", "11", "10"],
            "fields": [
                {"label": "Custom Clearance", "value": "5"},
                {"label": "Fuel Surcharge", "value": "0.1993"},
            ],
        }
        quote = calculate_dhl_quote(lane, [0.5, 1, 1.5, 2, 2.5], 2.2, 0.01, 0.45)
        self.assertEqual(quote["chargeableWeight"], 2)
        self.assertEqual(quote["freight"], 22)
        self.assertEqual(quote["custom"], 5)
        self.assertAlmostEqual(quote["fuel"], 12.15)
        self.assertAlmostEqual(quote["total"], 39.15)

    def test_uses_highest_saved_weekly_rate_and_tracks_changes(self):
        rates = {
            "ap_eu_mena_ssa": 50,
            "us_export": 34,
            "us_import": 37.75,
            "mx_latam": 34,
            "ca": 34,
            "eu": 37,
            "mena": 48.5,
        }
        self.assertEqual(dhl_fuel_rate(rates), 0.5)
        rates["mena"] = 51
        self.assertEqual(dhl_fuel_rate(rates), 0.51)

    def test_rejects_an_empty_weekly_rate_matrix(self):
        with self.assertRaisesRegex(ValueError, "No DHL weekly fuel rates"):
            dhl_fuel_rate({})


if __name__ == "__main__":
    unittest.main()