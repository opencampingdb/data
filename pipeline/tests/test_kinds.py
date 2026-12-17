"""Tests for pipeline.kinds: the kind vocabulary and how OSM tags map to it."""

import pytest

from pipeline.common import GROUPS, KIND_GROUP, KINDS
from pipeline.kinds import classify, container_type


def test_vocabulary_has_the_otwd_codes_and_our_extensions():
    otwd = [
        "free_camp", "paid_campground", "caravan_park", "national_park_campsite",
        "state_forest_campsite", "showground", "rest_area", "dump_point",
        "drinking_water_point", "public_toilet", "public_shower", "laundromat",
        "information_centre", "attraction", "lookout", "swimming_spot", "boat_ramp",
        "fuel", "lpg_refill_swap", "mechanic", "hospital_emergency", "ferry_terminal",
    ]
    assert list(KINDS) == otwd + [
        "campground", "picnic_site", "farm_stay", "backpacker_hostel", "roofed_accommodation",
        "long_vehicle_parking", "food_and_drink", "recreation_area", "heritage", "experience",
        "reserve_campsite",
    ]
    assert set(KIND_GROUP.values()) == set(GROUPS)
    assert KIND_GROUP["campground"] == "overnight"
    assert KIND_GROUP["picnic_site"] == "utility"
    assert KIND_GROUP["hospital_emergency"] == "emergency"
    assert KIND_GROUP["ferry_terminal"] == "transport"


CAMP = {"tourism": "camp_site"}


@pytest.mark.parametrize(
    "tags, inside, kind",
    [
        # Containment comes first, in the order park, forest, reserve, showground.
        (CAMP, {"park"}, "national_park_campsite"),
        ({**CAMP, "fee": "yes"}, {"park"}, "national_park_campsite"),
        (CAMP, {"forest"}, "state_forest_campsite"),
        (CAMP, {"showground"}, "showground"),
        (CAMP, {"park", "showground"}, "national_park_campsite"),
        (CAMP, {"park", "forest"}, "national_park_campsite"),
        (CAMP, {"forest", "showground"}, "state_forest_campsite"),
        (CAMP, {"reserve"}, "reserve_campsite"),
        ({**CAMP, "fee": "yes"}, {"reserve"}, "reserve_campsite"),
        (CAMP, {"park", "reserve"}, "national_park_campsite"),
        (CAMP, {"forest", "reserve"}, "state_forest_campsite"),
        (CAMP, {"reserve", "showground"}, "reserve_campsite"),
        # Then the fee.
        ({**CAMP, "fee": "no"}, set(), "free_camp"),
        ({**CAMP, "fee": "yes"}, set(), "paid_campground"),
        ({**CAMP, "fee": "$15 a night"}, set(), "paid_campground"),
        (CAMP, set(), "campground"),
        ({**CAMP, "fee": "donation"}, set(), "campground"),
        # caravans=yes does not make a camp site a caravan park.
        ({**CAMP, "caravans": "yes", "fee": "no"}, set(), "free_camp"),
        # A camp site that is also a rest area is classified as a camp site.
        ({**CAMP, "highway": "rest_area", "fee": "no"}, set(), "free_camp"),
        # Caravan sites ignore containment.
        ({"tourism": "caravan_site"}, {"park"}, "caravan_park"),
        ({"tourism": "caravan_site", "fee": "no"}, set(), "free_camp"),
        ({"tourism": "caravan_site", "fee": "yes"}, set(), "caravan_park"),
        # A station or farm stay by its name, ahead of the fee.
        ({**CAMP, "name": "Mount Gipps Station", "fee": "yes"}, set(), "farm_stay"),
        ({**CAMP, "name": "Bonus Downs Farmstay"}, set(), "farm_stay"),
        ({**CAMP, "name": "Glen Erin Farm Stay"}, set(), "farm_stay"),
        ({**CAMP, "name": "Olive Hill Farm, Margaret River"}, set(), "farm_stay"),
        ({"tourism": "caravan_site", "name": "Fraser Range Station Caravan Park"}, set(), "farm_stay"),
        # A station stay and a winery or vineyard stay by name.
        ({**CAMP, "name": "Glen Hope Stationstay"}, set(), "farm_stay"),
        ({**CAMP, "name": "Barnhill Beachside Station Stay"}, set(), "farm_stay"),
        ({**CAMP, "name": "Rangemore Estate Winery"}, set(), "farm_stay"),
        ({**CAMP, "name": "Warrego Wines", "fee": "yes"}, set(), "farm_stay"),
        ({"tourism": "caravan_site", "name": "Hilltop Vineyard Camping"}, set(), "farm_stay"),
        # A holiday park named for vineyards is still a holiday park.
        ({"tourism": "caravan_site", "name": "Perth Vineyards Holiday Park (Big 4)"}, set(), "caravan_park"),
        ({**CAMP, "name": "Vineyard Station Rest Area", "fee": "no"}, set(), "free_camp"),
        # Homestead, glamping and bush camp names are too often something else
        # (a roadhouse, a council camp, a beach glamping site): left to the confirmed list.
        ({**CAMP, "name": "Boondooma Homestead", "fee": "yes"}, set(), "paid_campground"),
        ({**CAMP, "name": "Mornington Peninsula Glamping"}, set(), "campground"),
        ({**CAMP, "name": "Apex Park Bush Camp", "fee": "no"}, set(), "free_camp"),
        # Station or farm as part of a creek, beach or road name.
        ({**CAMP, "name": "Sheep Station Creek Campground"}, set(), "campground"),
        ({**CAMP, "name": "Station Beach Camping Area", "fee": "no"}, set(), "free_camp"),
        ({**CAMP, "name": "The Gorge Heifer Station Rd"}, set(), "campground"),
        ({**CAMP, "name": "Central Station Campground"}, set(), "campground"),
        ({**CAMP, "name": "Honeysuckle Creek Tracking Station"}, set(), "campground"),
        # A winery camp in a park is a park camp.
        ({**CAMP, "name": "Old Winery Campground"}, {"park"}, "national_park_campsite"),
        # Containment still comes first: a homestead camp in a park is a park camp.
        ({**CAMP, "name": "Bullita Station Campground"}, {"park"}, "national_park_campsite"),
        # Names that only look like a station or farm.
        ({**CAMP, "name": "Cobdogla Pump Station", "fee": "no"}, set(), "free_camp"),
        ({**CAMP, "name": "Farm Beach Campground"}, set(), "campground"),
        ({**CAMP, "name": "Wind Farm Lookout Parking Area"}, set(), "campground"),
        ({**CAMP, "name": "Whaling Station"}, set(), "campground"),
        ({**CAMP, "name": "Watheroo Station Tavern", "fee": "no"}, set(), "free_camp"),
        ({**CAMP, "name": "Stationery Creek"}, set(), "campground"),
        # fee=no on a holiday, tourist or caravan park or a resort is not trusted.
        ({"tourism": "caravan_site", "name": "Lane Cove River Tourist Park", "fee": "no"}, set(), "caravan_park"),
        ({"tourism": "caravan_site", "name": "Mallacoota Foreshore Holiday Park", "fee": "no"}, set(), "caravan_park"),
        ({**CAMP, "name": "Three Springs Short Stay Caravan Park", "fee": "no"}, set(), "campground"),
        ({**CAMP, "name": "Bay Views Resort", "fee": "no"}, set(), "campground"),
        ({**CAMP, "name": "Seaside Tourist Park", "fee": "yes"}, set(), "paid_campground"),
        (
            {"tourism": "caravan_site", "name": "Lighthouse Beach", "fee": "no",
             "website": "https://lighthousebeachholidayvillage.com.au"},
            set(),
            "caravan_park",
        ),
        # A park chain's name or domain says so too.
        ({"tourism": "caravan_site", "name": "Discovery Parks - Lane Cove", "fee": "no"}, set(), "caravan_park"),
        ({"tourism": "caravan_site", "name": "BIG4 Bright Holiday Park", "fee": "no"}, set(), "caravan_park"),
        ({"tourism": "caravan_site", "name": "NRMA Parks Ocean Beach", "fee": "no"}, set(), "caravan_park"),
        (
            {"tourism": "caravan_site", "name": "Lane Cove", "fee": "no",
             "website": "https://www.discoveryholidayparks.com.au/caravan-parks/new-south-wales/sydney/lane-cove"},
            set(),
            "caravan_park",
        ),
        ({"tourism": "caravan_site", "name": "Gday Rest Stop", "fee": "no"}, set(), "free_camp"),
        # Unless the name says it is free, or only a website path mentions parks.
        ({"tourism": "caravan_site", "name": "Barbour Park Free Caravan Park", "fee": "no"}, set(), "free_camp"),
        ({"tourism": "caravan_site", "name": "free caravan park", "fee": "no"}, set(), "free_camp"),
        (
            {**CAMP, "name": "GSC - Off White Street", "fee": "no",
             "website": "https://www.gwydir.nsw.gov.au/Venues/Caravan-Parks-and-Campgrounds/Campgrounds"},
            set(),
            "free_camp",
        ),
        ({**CAMP, "name": "Hebel Hotel Freecamp", "fee": "no"}, set(), "free_camp"),
        ({**CAMP, "name": "Parkside Rest", "fee": "no"}, set(), "free_camp"),
        # A park chain's brand tag counts too.
        ({"tourism": "caravan_site", "name": "Lake Bend", "brand": "BIG4", "fee": "no"}, set(), "caravan_park"),
        ({**CAMP, "name": "Lake Bend", "brand": "YHA", "fee": "no"}, set(), "free_camp"),
        # fee=donation is not free and not paid.
        ({**CAMP, "fee": "donation"}, set(), "campground"),
        # Roofed places to stay.
        ({"tourism": "hostel"}, set(), "backpacker_hostel"),
        ({"tourism": "motel"}, set(), "roofed_accommodation"),
        ({"tourism": "chalet"}, set(), "roofed_accommodation"),
        ({"tourism": "hotel"}, set(), None),
    ],
)
def test_overnight_precedence(tags, inside, kind):
    assert classify(tags, frozenset(inside)) == kind


@pytest.mark.parametrize(
    "tags, kind",
    [
        ({"highway": "rest_area"}, "rest_area"),
        ({"highway": "services"}, None),
        ({"amenity": "sanitary_dump_station"}, "dump_point"),
        ({"amenity": "water_point"}, "drinking_water_point"),
        ({"amenity": "drinking_water"}, "drinking_water_point"),
        ({"amenity": "toilets"}, "public_toilet"),
        ({"amenity": "shower"}, "public_shower"),
        ({"shop": "laundry", "self_service": "yes"}, "laundromat"),
        ({"shop": "laundry"}, None),
        ({"tourism": "information", "information": "office"}, "information_centre"),
        ({"tourism": "information", "information": "visitor_centre"}, "information_centre"),
        ({"tourism": "information", "information": "board"}, None),
        ({"tourism": "attraction"}, "attraction"),
        ({"tourism": "viewpoint"}, "lookout"),
        ({"tourism": "viewpoint", "attraction": "yes"}, "lookout"),
        ({"tourism": "attraction", "leisure": "slipway"}, "boat_ramp"),
        ({"leisure": "swimming_area"}, "swimming_spot"),
        ({"leisure": "bathing_place"}, "swimming_spot"),
        ({"leisure": "swimming_pool", "access": "yes"}, "swimming_spot"),
        ({"leisure": "swimming_pool", "access": "public"}, "swimming_spot"),
        ({"leisure": "swimming_pool"}, None),
        ({"leisure": "swimming_pool", "access": "private"}, None),
        ({"natural": "beach"}, None),
        ({"leisure": "slipway"}, "boat_ramp"),
        ({"amenity": "fuel"}, "fuel"),
        ({"amenity": "fuel", "fuel:lpg": "yes"}, "fuel"),
        ({"shop": "gas"}, "lpg_refill_swap"),
        ({"shop": "car_repair"}, "mechanic"),
        ({"amenity": "hospital", "emergency": "yes"}, "hospital_emergency"),
        ({"amenity": "hospital"}, None),
        ({"amenity": "hospital", "emergency": "no"}, None),
        ({"amenity": "ferry_terminal"}, "ferry_terminal"),
        ({"tourism": "picnic_site"}, "picnic_site"),
        ({"tourism": "picnic_site", "amenity": "toilets"}, "public_toilet"),
        ({"amenity": "bench"}, None),
        ({}, None),
    ],
)
def test_other_kinds(tags, kind):
    assert classify(tags) == kind


@pytest.mark.parametrize(
    "tags, expected",
    [
        ({"boundary": "national_park"}, "park"),
        # A park class or agency makes a national park only when the area says so.
        ({"boundary": "protected_area", "protect_class": "2", "name": "Cape Range National Park"}, "park"),
        ({"boundary": "protected_area", "protect_class": "1b", "protection_title": "National Park"}, "park"),
        ({"boundary": "protected_area", "protect_class": "2", "official_name": "Kakadu National Park"}, "park"),
        ({"boundary": "protected_area", "protect_class": "7"}, None),
        ({"boundary": "protected_area"}, None),
        ({"boundary": "protected_area", "operator": "Parks Victoria", "name": "Wilsons Promontory National Park"}, "park"),
        ({"boundary": "protected_area", "operator": "NSW National Parks and Wildlife Service", "name": "Murramarang National Park"}, "park"),
        ({"boundary": "protected_area", "protect_class": "7", "operator": "QPWS", "protection_title": "National Park"}, "park"),
        # Everything else a park class or agency covers is a reserve.
        ({"boundary": "protected_area", "protect_class": "2"}, "reserve"),
        ({"boundary": "protected_area", "operator": "Parks Victoria", "name": "Lake Tyers Forest Park"}, "reserve"),
        ({"boundary": "protected_area", "operator": "NSW National Parks and Wildlife Service"}, "reserve"),
        ({"boundary": "protected_area", "protect_class": "7", "operator": "QPWS", "protection_title": "Conservation Park"}, "reserve"),
        (
            {
                "boundary": "protected_area",
                "protect_class": "2",
                "operator": "Western Australian Department of Biodiversity, Conservation and Attractions",
                "name": "Nyingguulu (Ningaloo) Coastal Reserve 5(1)(h) Reserve",
                "protection_title": "5(1)(h) Reserve",
            },
            "reserve",
        ),
        ({"landuse": "forest", "operator": "Forestry Corporation of NSW"}, "forest"),
        ({"landuse": "forest", "operator": "VicForests"}, "forest"),
        ({"landuse": "forest", "operator": "Acme Timber Pty Ltd"}, None),
        ({"landuse": "forest"}, None),
        # A state forest tagged as a protected area is a forest, not a park.
        ({"boundary": "protected_area", "protect_class": "6", "protection_title": "State Forest"}, "forest"),
        ({"landuse": "forest", "name": "Pilliga State Forest"}, "forest"),
        ({"landuse": "recreation_ground", "recreation_ground": "showground"}, "showground"),
        ({"landuse": "recreation_ground"}, None),
        ({"leisure": "showground"}, "showground"),
        ({"natural": "wood"}, None),
    ],
)
def test_container_types(tags, expected):
    assert container_type(tags) == expected


@pytest.mark.parametrize(
    "tags, kind",
    [
        ({"amenity": "parking", "motorhome": "designated"}, "long_vehicle_parking"),
        ({"amenity": "parking", "caravan": "designated"}, "long_vehicle_parking"),
        ({"amenity": "parking", "hgv": "designated"}, "long_vehicle_parking"),
        ({"amenity": "parking", "motorhome": "yes"}, None),
        ({"amenity": "parking"}, None),
        ({"tourism": "museum"}, "heritage"),
        ({"tourism": "gallery"}, "heritage"),
        ({"tourism": "attraction", "historic": "monument"}, "attraction"),
        ({"amenity": "pub"}, "food_and_drink"),
        ({"amenity": "cafe"}, None),
        ({"amenity": "restaurant"}, None),
    ],
)
def test_new_kinds_from_osm(tags, kind):
    assert classify(tags) == kind
