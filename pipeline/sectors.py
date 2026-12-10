"""Sorts companies into the 11 sectors investors use, from the SEC's industry code (SIC).

The SEC gives every company a four-digit Standard Industrial Classification code. The ranges
below map those codes onto the familiar sectors. It's an approximation: a few companies land in
a different sector than a data vendor would put them (Alphabet's code, 7370, is "computer
services", so it shows as Technology rather than Communication Services).
"""

import re

from config import CYCLICAL_SECTORS

# (first code, last code, sector), checked in order; the first match wins.
RANGES = [
    (100, 299, "Consumer Defensive"),     # crops and livestock
    (700, 799, "Consumer Defensive"),     # agricultural services
    (800, 899, "Basic Materials"),        # forestry
    (900, 999, "Consumer Defensive"),     # fishing
    (1000, 1099, "Basic Materials"),      # metal mining
    (1200, 1299, "Energy"),               # coal
    (1300, 1399, "Energy"),               # oil and gas
    (1400, 1499, "Basic Materials"),      # quarries
    (1520, 1531, "Consumer Cyclical"),    # homebuilders
    (1500, 1799, "Industrials"),          # construction
    (2000, 2099, "Consumer Defensive"),   # food
    (2100, 2199, "Consumer Defensive"),   # tobacco
    (2200, 2399, "Consumer Cyclical"),    # textiles and apparel
    (2400, 2499, "Basic Materials"),      # lumber
    (2500, 2599, "Consumer Cyclical"),    # furniture
    (2600, 2699, "Basic Materials"),      # paper
    (2700, 2799, "Communication Services"),  # publishing
    (2830, 2839, "Healthcare"),           # drugs
    (2840, 2844, "Consumer Defensive"),   # soap and cosmetics
    (2800, 2899, "Basic Materials"),      # chemicals
    (2900, 2999, "Energy"),               # refining
    (3010, 3021, "Consumer Cyclical"),    # tires and footwear
    (3000, 3099, "Industrials"),          # rubber and plastics
    (3100, 3199, "Consumer Cyclical"),    # leather
    (3200, 3399, "Basic Materials"),      # glass, cement, metals
    (3400, 3499, "Industrials"),          # fabricated metal
    (3570, 3579, "Technology"),           # computers
    (3500, 3599, "Industrials"),          # machinery
    (3630, 3639, "Consumer Cyclical"),    # household appliances
    (3651, 3652, "Technology"),           # consumer electronics
    (3660, 3679, "Technology"),           # telecom equipment and semiconductors
    (3600, 3699, "Industrials"),          # electrical equipment
    (3710, 3716, "Consumer Cyclical"),    # cars, trucks, RVs
    (3750, 3751, "Consumer Cyclical"),    # motorcycles and bicycles
    (3790, 3799, "Consumer Cyclical"),    # other vehicles
    (3700, 3799, "Industrials"),          # aircraft, ships, rail, defense
    (3812, 3812, "Industrials"),          # defense electronics
    (3820, 3829, "Technology"),           # measuring instruments
    (3840, 3851, "Healthcare"),           # medical devices
    (3860, 3869, "Technology"),           # photographic equipment
    (3870, 3879, "Consumer Cyclical"),    # watches
    (3800, 3899, "Technology"),
    (3910, 3919, "Consumer Cyclical"),    # jewelry
    (3940, 3949, "Consumer Cyclical"),    # toys and sporting goods
    (3900, 3999, "Industrials"),
    (4610, 4619, "Energy"),               # pipelines
    (4724, 4724, "Consumer Cyclical"),    # travel agencies
    (4000, 4799, "Industrials"),          # railroads, trucking, shipping, airlines
    (4800, 4899, "Communication Services"),
    (4920, 4922, "Energy"),               # gas transmission
    (4950, 4959, "Industrials"),          # waste management
    (4900, 4999, "Utilities"),
    (5045, 5045, "Technology"),           # computer distributors
    (5065, 5065, "Technology"),           # electronic parts distributors
    (5047, 5047, "Healthcare"),
    (5122, 5122, "Healthcare"),           # drug wholesalers
    (5140, 5149, "Consumer Defensive"),   # grocery wholesalers
    (5170, 5172, "Energy"),               # fuel distributors
    (5000, 5199, "Industrials"),          # other wholesale
    (5310, 5399, "Consumer Defensive"),   # discount and warehouse stores
    (5400, 5499, "Consumer Defensive"),   # grocery stores
    (5912, 5912, "Healthcare"),           # drug stores
    (5200, 5999, "Consumer Cyclical"),    # other retail and restaurants
    (6770, 6770, "Shell company"),        # blank-check companies (SPACs)
    (6792, 6792, "Energy"),               # oil royalty traders
    (6795, 6795, "Basic Materials"),      # mineral royalty traders
    (6798, 6798, "Real Estate"),          # REITs
    (6500, 6599, "Real Estate"),
    (6000, 6799, "Financial Services"),
    (7010, 7041, "Consumer Cyclical"),    # hotels
    (7200, 7299, "Consumer Cyclical"),    # personal services
    (7310, 7319, "Communication Services"),  # advertising
    (7370, 7379, "Technology"),           # software and computer services
    (7300, 7399, "Industrials"),          # business services
    (7500, 7599, "Consumer Cyclical"),    # auto services
    (7800, 7899, "Communication Services"),  # film and TV
    (7900, 7999, "Consumer Cyclical"),    # recreation and casinos
    (8000, 8099, "Healthcare"),
    (8200, 8299, "Consumer Defensive"),   # education
    (8731, 8731, "Healthcare"),           # biological research
    (8000, 8999, "Industrials"),          # engineering, consulting and other services
]

# Industries outside those sectors whose profits also swing with the cycle.
CYCLICAL_CODES = {
    3674: "semiconductors",
    3672: "circuit boards",
    4400: "shipping", 4412: "shipping", 4424: "shipping",
    4512: "airlines",
    3531: "construction machinery",
    3523: "farm machinery",
}


def sector_for(sic):
    try:
        code = int(sic)
    except (TypeError, ValueError):
        return ""
    for lo, hi, name in RANGES:
        if lo <= code <= hi:
            return name
    return ""


def cyclical_for(sic, sector):
    try:
        code = int(sic)
    except (TypeError, ValueError):
        code = None
    return sector in CYCLICAL_SECTORS or code in CYCLICAL_CODES


SMALL_WORDS = {"and", "or", "of", "the", "in", "for", "to", "from", "with", "on", "at", "by"}


def industry_name(desc):
    """SEC descriptions arrive in capitals ("SERVICES-PREPACKAGED SOFTWARE")."""
    if not desc:
        return ""
    text = re.sub(r"\bnec\b", "", desc.lower())  # "not elsewhere classified"
    first = [True]

    def cap(m):
        w = m.group(0)
        if first[0]:
            first[0] = False
            return w.capitalize()
        return w if w in SMALL_WORDS else w.capitalize()

    text = re.sub(r"[a-z]+", cap, text)
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"\s+,", ",", text).strip(" ,")
