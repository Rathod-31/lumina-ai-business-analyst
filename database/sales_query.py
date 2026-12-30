"""Compile supported sales questions from fixed expressions and typed dates."""
import calendar
import math
import re
from dataclasses import dataclass
from datetime import date, timedelta

from database.region_scope import EXCLUSION, REGION, REGIONS, SEPARATE, unresolved_location

_MONTHS = "|".join(calendar.month_name[1:] + calendar.month_abbr[1:]).lower()
CALENDAR_PERIOD = rf"(?:(?:q[1-4]|{_MONTHS}) )?(?:19|20)\d{{2}}"

METRICS = {
    "total_revenue": "ROUND(SUM(s.revenue), 2)",
    "avg_revenue": "ROUND(AVG(s.revenue), 2)",
    "total_units": "SUM(s.quantity)",
    "order_count": "COUNT(*)",
    "customer_count": "COUNT(DISTINCT s.customer_id)",
    "product_count": "COUNT(DISTINCT s.product_id)",
}
DIMENSIONS = {
    "region": "r.name", "product": "p.name", "category": "p.category",
    "customer": "c.name", "segment": "c.segment", "company": "b.name",
    "month": "SUBSTR(s.sale_date, 1, 7)", "year": "SUBSTR(s.sale_date, 1, 4)",
    "day": "SUBSTR(s.sale_date, 1, 10)",
    "quarter": "SUBSTR(s.sale_date,1,4) || '-Q' || CAST((CAST(SUBSTR(s.sale_date,6,2) AS INTEGER)-1)/3+1 AS INTEGER)",
}
JOINS = {
    "r": "regions r ON r.id = s.region_id", "p": "products p ON p.id = s.product_id",
    "c": "customers c ON c.id = s.customer_id", "b": "companies b ON b.id = s.company_id",
}


class Unsupported(ValueError):
    pass


def month_start(day, offset):
    year, month = divmod(day.year * 12 + day.month - 1 + offset, 12)
    return date(year, month + 1, 1)


TWO_MONTHS = re.compile(
    r"\b(?:(?:this|current) month and (?:last|previous) month|"
    r"(?:last|previous) month and (?:this|current) month)\b"
)
RELATIVE = re.compile(r"\b(?:(?:this|last|previous|current) (?:month|quarter|year|week)"
                      r"|(?:last|past) \d+ days?|today|yesterday)\b")


_NUMBERS = {word: str(n) for n, word in enumerate(
    "one two three four five six seven eight nine ten".split(), 1)}
_STATUS = re.compile(r"\b(?:cancelled|canceled|cancellations?|delivered|pending|returned|"
                     r"completed|shipped|refunded|unpaid|paid|failed|order status)\b")
_ABSENT = re.compile(r"\b(?:zero|0|no|without) (?:recorded )?(?:sales|orders?|revenue|transactions?)\b")


def normalize_sales(q):
    q = q.rstrip("?.!").rstrip()
    q = re.sub(r"\b(top|bottom|which) ([a-z]+)\b",
               lambda m: m[1] + " " + _NUMBERS.get(m[2], m[2]), q)
    q = re.sub(r"\bwhich (\d+) customers spent the (most|least)\b",
               lambda m: ("top " if m[2] == "most" else "bottom ") + m[1] + " customers by revenue", q)
    q = re.sub(r"\b(best|worst) (month|day|quarter|year) by (revenue|sales)\b",
               lambda m: ("highest " if m[1] == "best" else "lowest ") + m[2] + " by " + m[3], q)
    # Match compound dimensions before their shorter entity names.
    q = re.sub(r"\bproduct categor(?:y|ies)\b", "category", q)
    q = re.sub(r"\bcustomer segments?\b", "segment", q)
    q = re.sub(r"\bmid market\b", "mid-market", q)
    q = re.sub(r"\bpichh?le(?: (\d{1,3}))? (?:mahin(?:e|o|on)|months?)\b",
               lambda m: f"last {m[1]} months" if m[1] else "last month", q)
    q = re.sub(r"\biss? (?:mahine|month)\b", "this month", q)
    q = re.sub(r"\baur\b", "and", q)
    q = re.sub(r"\bsabse (?:zyada|zyda|jyada|jada|adhik)\b", "highest", q)
    q = re.sub(r"\bsabse (?:kam|kum)\b", "lowest", q)
    q = re.sub(r"\bhar (region|category|product|customer|month)\b", r"each \1", q)
    return re.sub(r"\b(category|segment)[ -]wise\b", r"by \1", q)


def mixed_measures(q):
    money = r"(?:total )?(?:revenue|sales|turnover)"
    count = r"(?:total )?(?:units(?: sold)?|orders?|quantity|transactions?)"
    link = r"\s+(?:and|or|plus)\s+"
    return bool(re.search(rf"\b(?:{money}{link}{count}|{count}{link}{money})\b", q))



def region_request(q):
    if unresolved_location(q):
        raise Unsupported
    names = re.findall(rf"\b{REGION}(?:ern)?\b", q)
    separate = bool(SEPARATE.search(q))
    if separate and (len(set(names)) < 2 or re.search(r"\b(combined|together)\b", q)):
        raise Unsupported
    split = separate or bool(re.search(r"\b(?:sabhi|saare|baaki|baki) regions?\b", q))
    if not EXCLUSION.search(q):
        return False, split
    # Two operands must form a complete request. Extra qualifiers could
    # describe a third region, another metric or a different grouping.
    if len(names) == 2:
        pair = rf"{REGION} and {REGION}"
        english = (rf"(?:show )?(?:total )?(?:sales|revenue)(?: by region)? (?:in {CALENDAR_PERIOD} )?"
                   rf"(?:without|leaving out|leave out|(?:for )?all (?:regions? )?but) {pair}")
        hindi = (rf"{pair} (?:ke (?:ala[wv]a|bina)|ko hataa? ?kar) "
                 rf"(?:(?:baaki|baki|sabhi|saare) regions ki |total )?"
                 rf"(?:sales|revenue)(?: dikhao| batao)?")
        if names[0] == names[1] or not re.fullmatch(rf"(?:{english}|{hindi})[?!.]*", q):
            raise Unsupported
        return True, split
    if len(names) != 1 or len(EXCLUSION.findall(q)) != 1:
        raise Unsupported
    match = re.search(
        rf"\b(?:(?:without|leaving out|leave out|all (?:regions? )?but) {REGION}|"
        rf"{REGION} (?:ke (?:ala[wv]a|bina)|ko hataa? ?kar))\b", q)
    if not match or re.match(r"\s*(?:(?:and|or|plus)\b|[,&/])", q[match.end():]):
        raise Unsupported
    return True, split


def sales_clarification(question):
    q = normalize_sales(" ".join(question.lower().split()))
    if _STATUS.search(q):
        return "Order status is unavailable in the sales data. Should I count all recorded orders?"
    if _ABSENT.search(q):
        return "This report only covers recorded transactions. Should I show products with recorded sales?"
    if re.search(r"\bcompare\b.*\b(?:with|to) (?:last|previous) year\b", q):
        return "Please include the comparison year, for example 'Compare revenue in West for January 2025 with last year'."
    if re.search(r"\bbikri\b", q):
        return ("Please specify a supported region or time period for sales. "
                "Try 'West ki bikri batao' or 'Pichle mahine ki bikri dikhao'.")
    if unresolved_location(q) or EXCLUSION.search(q) or SEPARATE.search(q):
        return ("Which region should I include or leave out? Choose North, South, East, West "
                "or Central. For one exclusion, try 'Revenue by region without North'.")
    if re.search(r"\b(pichh?le|agle|agla|mahino[n]?|mahine|kal|aaj)\b", q) or re.search(r"\b(last|past|previous) \d+ months?\b", q):
        return "Please give one date range or choose 1 to 120 completed months."
    if re.search(r"\b(weeks?|half of|first quarter|second quarter|third quarter|fourth quarter)\b", q) or len(
            re.findall(r"\b(?:" + "|".join(calendar.month_name[1:]).lower() + r")\b", q)) > 1:
        return "Please specify the dates as 'from YYYY-MM-DD to YYYY-MM-DD'."
    if mixed_measures(q):
        return "Which single metric should I show first, revenue or quantity/count?"
    if len(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", q)) > 1:
        return ("Do you mean two separate dates or an inclusive range? "
                "Use 'from YYYY-MM-DD to YYYY-MM-DD' for a range or ask about one date at a time.")
    if len(RELATIVE.findall(q)) > 1 or len(re.findall(r"\bq[1-4]\b", q)) > 1:
        return "Please choose one time period or provide a start and end date."
    return "Please specify a supported sales metric and grouping."


def period(q, today):
    """Use half-open intervals, including both dates for an explicit range."""
    tomorrow = today + timedelta(days=1)
    dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", q)
    years = re.findall(r"\b(?:19|20)\d{2}\b", q)
    quarters = re.findall(r"\bq([1-4])\b", q)
    months = [i for i in range(1, 13) if re.search(
        rf"\b(?:{calendar.month_name[i]}|{calendar.month_abbr[i]})\b", q, re.I)]
    relative = RELATIVE.findall(q)
    completed = re.findall(r"\b(?:previous|last|past) (\d+) months?\b", q)
    if completed:
        if len(completed) != 1 or dates or years or quarters or months or relative:
            raise Unsupported
        n = int(completed[0])
        if not 1 <= n <= 120:
            raise Unsupported
        return month_start(today, -n), month_start(today, 0)
    if dates:
        if relative or months or quarters or len(years) > len(dates):
            raise Unsupported
        if len(dates) == 2:
            between = q.split(dates[0], 1)[1].split(dates[1], 1)[0].strip()
            if between not in ("to", "through", "until", "-", "–"):
                if between != "and" or "between " + dates[0] not in q:
                    raise Unsupported
        try:
            days = list(map(date.fromisoformat, dates))
            if len(days) > 2 or days[-1] < days[0]:
                raise Unsupported
            return days[0], days[-1] + timedelta(days=1)
        except (ValueError, OverflowError):
            raise Unsupported("Invalid range")
    if len(years) > 1 or len(months) + len(quarters) > 1:
        raise Unsupported
    if re.search(r"\bq(?![1-4]\b)\d+\b", q):
        raise Unsupported
    if relative and years:
        raise Unsupported
    if TWO_MONTHS.search(q) and len(relative) == 2 and not (months or quarters):
        return month_start(today, -1), tomorrow
    if len(relative) > 1:
        raise Unsupported
    if relative and (months or quarters):
        if not relative[0].endswith(" year"):
            raise Unsupported
        year = today.year - int(relative[0] in ("last year", "previous year"))
        q = q.replace(relative[0], str(year))
        years = [str(year)]
    if match := re.search(r"\b(?:last|past) (\d{1,4}) days?\b", q):
        n = int(match[1])
        if not n:
            raise Unsupported
        return tomorrow - timedelta(days=n), tomorrow
    if "yesterday" in q:
        return today - timedelta(days=1), today
    if "today" in q:
        return today, tomorrow
    if match := re.search(r"\b(this|last|previous|current) (month|quarter|year|week)\b", q):
        past = match[1] in ("last", "previous")
        if match[2] == "week":
            start = today - timedelta(days=today.weekday())
            return (start - timedelta(days=7), start) if past else (start, tomorrow)
        size = {"month": 1, "quarter": 3, "year": 12}[match[2]]
        start = month_start(today, -((today.month - 1) % size))
        return (month_start(start, -size), start) if past else (start, tomorrow)
    if quarters or months:
        num = months[0] if months else 3 * int(quarters[0]) - 2
        size = 1 if months else 3
        if not years:
            return num, num + size
        start = date(int(years[0]), num, 1)
        return start, month_start(start, size)
    if years:
        return date(int(years[0]), 1, 1), date(int(years[0]) + 1, 1, 1)
    return None


@dataclass(frozen=True)
class SalesQuery:
    sql: str
    metric: str
    dimensions: tuple
    scope: str
    limit: int | None
    include_units: bool = False

    def check(self, rows):
        expected = {*self.dimensions, self.metric}
        if self.include_units:
            expected.add("total_units")
        for row in rows:
            if set(row) != expected:
                raise ValueError("Unexpected sales columns")
            if self.include_units and type(row["total_units"]) is not int:
                if self.dimensions or row["total_units"] is not None or row[self.metric] is not None:
                    raise ValueError("Invalid total units")
            value = row[self.metric]
            if value is None and not self.dimensions and self.metric in ("total_units", "avg_revenue", "total_revenue"):
                continue
            if type(value) not in (float, int) or not math.isfinite(value):
                raise ValueError("Invalid metric")
            if self.metric.endswith("_count") and (type(value) is not int or value < 0):
                raise ValueError("Invalid count")
        if any(any(row[d] is None for d in self.dimensions) for row in rows):
            raise ValueError("Missing dimension")
        if self.limit and len(rows) > self.limit:
            raise ValueError("Too many groups")
        if not self.dimensions and len(rows) != 1:
            raise ValueError("Expected one aggregate")


def compile_sales(question, today=None):
    q = normalize_sales(" ".join(question.lower().split()))
    if re.search(r"\bbikri\b", q):
        # Only accept familiar modifiers. Never discard an unknown place or date.
        if not re.fullmatch(
                r"(?:(?:last month|this month|last \d+ months|region wise|by region|"
                r"north|south|east|west|central|ki|ka|kul|total|kitni) )*"
                r"bikri(?: (?:kitni|hui|hai|thi|batao|dikhao|by region|region wise))*[?!.]*", q):
            raise Unsupported
        q = re.sub(r"\bbikri\b", "sales", q)
    if _STATUS.search(q) or _ABSENT.search(q):
        raise Unsupported
    if re.search(r"\b(?:best(?! selling)|worst)\b", q):
        raise Unsupported
    # A remaining quantity after "which" was not mapped to a supported rank.
    if re.search(r"\bwhich \d+ (?:products?|customers?|regions?|categories|months?|quarters?)\b", q):
        raise Unsupported
    if re.search(r"\b(?:top|bottom|which) (?:eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
                 r"seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|hundred)\b", q):
        raise Unsupported
    if not q.startswith("compare "):
        q = re.sub(r"\b(?:year[ -]to[ -]date|ytd)\b", "this year", q)
    exclude, split_regions = region_request(q)
    q = re.sub(r"\bside by side\b", "separately", q)
    comparison = re.fullmatch(r"compare year-to-date revenue in (north|south|east|west|central) with last year", q)
    calendar_match = re.fullmatch(
        rf"compare revenue in ({REGION}) for ({CALENDAR_PERIOD}) with last year", q, re.I)
    if comparison or calendar_match:
        now = today or date.today()
        if calendar_match:
            region = calendar_match[1].title()
            start, stop = period(calendar_match[2], now)
            if stop > now:
                raise Unsupported
            prior_start = start.replace(year=start.year-1)
            prior_stop = stop.replace(year=stop.year-1)
            scope = (f"{region}, matched periods {prior_start} to {prior_stop-timedelta(days=1)} "
                     f"and {start} to {stop-timedelta(days=1)}")
        else:
            region = comparison[1].title()
            last = date(now.year - 1, now.month, min(now.day, calendar.monthrange(now.year - 1, now.month)[1]))
            start, stop = now.replace(month=1, day=1), now + timedelta(days=1)
            prior_start, prior_stop = last.replace(month=1, day=1), last + timedelta(days=1)
            scope = f"{region}, year to date through {last} and {now}"
        sql = (f"SELECT {DIMENSIONS['year']} AS year, {METRICS['total_revenue']} AS total_revenue "
               f"FROM sales s JOIN {JOINS['r']} WHERE r.name = '{region}' AND ("
               f"(s.sale_date >= '{prior_start}' AND s.sale_date < '{prior_stop}') OR "
               f"(s.sale_date >= '{start}' AND s.sale_date < '{stop}')) "
               f"GROUP BY {DIMENSIONS['year']} ORDER BY year")
        return SalesQuery(sql, "total_revenue", ("year",), scope, None)
    if re.search(r"\bcompare\b.*\b(?:with|to) (?:last|previous) year\b|\byear[ -]to[ -]date\b", q):
        raise Unsupported
    if re.search(r"\b(profits?|margin|costs?|discounts?|median|growth|percentage|refunds?|yoy|mom|since|before|after|excluding|except|above|below|over|under|more than|less than|per capita)\b|[<>%]", q):
        raise Unsupported
    if re.search(r"\b(?:growth rate|versus|vs|percent|ratio|change|percentile|per order|per transaction|per unit|fiscal|city|cities|countries|country|channel|state|store|week by week)\b", q):
        raise Unsupported
    if re.search(r"\b(pichh?le|agle|agla|mahine|mahino|mahinon|kal|aaj|sabse|sirf nahi|chhodkar)\b", q):
        raise Unsupported
    pair = re.search(r"\b(?:(?:revenue|sales) and (?:quantity|units(?: sold)?)|"
                     r"(?:quantity|units(?: sold)?) and (?:revenue|sales))\b", q)
    include_units = bool(pair and re.search(r"\b(dono|both)\b", q))
    if re.search(r"\bdono\b", q) and not include_units and not TWO_MONTHS.search(q):
        raise Unsupported
    if mixed_measures(q) and not include_units:
        raise Unsupported
    if include_units:
        if re.search(r"\b(average|avg|mean|orders?|transactions?|count|top|bottom|highest|lowest|rank)\b", q):
            raise Unsupported
        q = q[:pair.start()] + "revenue" + q[pair.end():]
    if re.search(r"\b(?:in|for|from)\s+(?:the )?(?:region of )?([a-z]+)", q):
        allowed = {"north", "south", "west", "east", "central", "northern", "southern",
                   "western", "eastern", "last", "previous", "this", "past", "current",
                   "yesterday", "today", "q", "each", "every", "all", "our", "my", "the",
                   "software", "hardware", "services", "electronics", "enterprise", "smb", "mid",
                   "database", "sql", "sales", "product", "customer", "region"}
        allowed.update(x.lower() for x in (*calendar.month_name, *calendar.month_abbr))
        for token in re.findall(r"\b(?:in|for|from)\s+(?:the )?(?:region of )?([a-z]+)", q):
            if token not in allowed and not re.search(r"\b(?:pdf|report|file|document|txt|csv)\b", q):
                raise Unsupported
    q = re.sub(r"\bterritor(?:y|ies)\b", "region", q)
    q = re.sub(r"\bbuyers?\b", "customer", q)
    q = re.sub(r"\b(region|product|customer|month)[ -]wise\b", r"by \1", q)
    q = re.sub(r"\b(categories|companies)\b", lambda m: m[1][:-3] + "y", q)
    q = re.sub(r"\b(regions|products|customers|segments|months|years|quarters)\b", lambda m: m[1][:-1], q)
    rank = re.search(r"\b(top|bottom|highest|lowest|most|fewest|least|best selling|rank)\b(?: (\d+))?", q)
    dims = ["region"] if split_regions else []
    for name in DIMENSIONS:
        if name in dims:
            continue
        if re.search(rf"\b(?:by|per|each|across|which|compare|rank|top|bottom|highest|lowest|and|vs|for every) (?:\d+ )?{name}\b", q) or (
            rank and re.search(rf"\b{name}\b", q) and name not in ("year", "month", "quarter", "day")
        ):
            dims.append(name)
    for word, key in (("daily", "day"), ("monthly", "month"), ("quarterly", "quarter"), ("yearly", "year")):
        if word in q and key not in dims:
            dims.append(key)
    if TWO_MONTHS.search(q):
        if rank or any(d in dims for d in ("day", "quarter", "year")):
            raise Unsupported
        if "month" not in dims:
            dims.append("month")
    if re.search(r"\b(average|avg|mean) (?:monthly|daily|yearly|quarterly)\b", q):
        raise Unsupported
    if re.search(r"\b(average|avg|mean)\b", q):
        if not re.search(r"\b(revenue|sales|deal|transaction|order value|turnover)\b", q):
            raise Unsupported
        metric = "avg_revenue"
    elif re.search(r"\b(?:how many|count of|number of) sales\b", q):
        metric = "order_count"
    elif re.search(r"\b(units?|quantity|volume)\b", q) and "transaction volume" not in q:
        metric = "total_units"
    elif re.search(r"\b(orders?|transactions?|deals?)\b", q) and not re.search(r"\b(revenue|sales)\b", q):
        metric = "order_count"
    elif re.search(r"\b(customer|product)\b", q) and re.search(r"\b(count|number of|how many|distinct|unique|fewest)\b", q):
        metric = "customer_count" if "customer" in q else "product_count"
    elif re.search(r"\b(sales|revenues?|turnover|sell|income|spend|spent)\b", q) or rank and dims:
        metric = "total_revenue"
    else:
        raise Unsupported
    if re.search(r"\bby (?!revenue|sales|units|total|order|customer|region|product|segment|category|company|year|month|quarter|day|quantity|average|turnover|transaction|the|our)\w+", q):
        raise Unsupported
    filters, labels = [], []
    span = period(q, today or date.today())
    if span:
        a, b = span
        if isinstance(a, int):
            filters.append(f"SUBSTR(s.sale_date,6,2) BETWEEN '{a:02d}' AND '{b-1:02d}'")
            labels.append(f"months {a:02d}–{b-1:02d} across all years")
        else:
            filters.append(f"s.sale_date >= '{a}' AND s.sale_date < '{b}'")
            labels.append(f"{a} to {b-timedelta(days=1)}")
    elif re.search(r"\b(last|previous|past|next|q\d+|week|ytd|mtd|yesterday)\b", q):
        raise Unsupported
    for expr, names in (("r.name", REGIONS),
                        ("p.category", ("Software", "Electronics", "Hardware", "Services")),
                        ("c.segment", ("Enterprise", "Mid-Market", "SMB"))):
        selected = [x for x in names if re.search(rf"\b{x.lower()}(?:ern)?\b", q)]
        if expr == "r.name" and exclude:
            filters.extend(f"r.name <> '{name}'" for name in selected)
            labels.append("excluding " + " and ".join(selected))
        elif selected:
            filters.append(expr + " IN (" + ", ".join(repr(x) for x in selected) + ")")
            labels.extend(selected)
    if rank and not dims:
        raise Unsupported
    ordinal = re.search(r"\b(second|2nd|third|3rd|\d+(?:st|nd|rd|th)|fourth|fifth)[ -]+(highest|lowest)\b", q)
    if ordinal and (not rank or ordinal[1] not in ("second", "2nd") or len(dims) != 1 or rank[2]):
        raise Unsupported
    if ordinal:
        labels.append(f"second {ordinal[2]}")
    if not span:
        labels.append("all recorded dates")
    partition = rank and re.search(r"\b(?:per|within|each|every) (?:each )?(region|category)\b", q)
    if partition:
        group = partition[1]
        if set(dims) != {group, "product"} or rank[1] not in ("top", "bottom"):
            raise Unsupported
        dims = [group, "product"]
    if rank and re.search(r"\b(?:per|within|in each|for each|every) (?:each )?(?:product|customer|segment|company|month|year|quarter|day)\b", q):
        raise Unsupported
    select = [f"{DIMENSIONS[d]} AS {d}" for d in dims] + [f"{METRICS[metric]} AS {metric}"]
    if include_units:
        select.append("SUM(s.quantity) AS total_units")
    if partition:
        select.append("s.product_id AS pid")
    sql = "SELECT " + ", ".join(select) + " FROM sales s"
    for alias, join in JOINS.items():
        if alias + "." in " ".join(select + filters):
            sql += " JOIN " + join
    if filters:
        sql += " WHERE " + " AND ".join(filters)
    limit = None
    if dims:
        keys = [DIMENSIONS[d] for d in dims]
        keys += [f"s.{d}_id" for d in dims if d in ("customer", "product", "company")]
        sql += " GROUP BY " + ", ".join(keys)
        # Rank aggregate groups inside each partition before applying the outer safety cap.
        if partition:
            n = int(rank[2] or 10)
            if not 1 <= n <= 1000:
                raise Unsupported
            order = "DESC" if rank[1] == "top" else "ASC"
            sql = (f"SELECT {group}, product, {metric} FROM ("
                   f"SELECT g.*, ROW_NUMBER() OVER (PARTITION BY {group} "
                   f"ORDER BY {metric} {order}, product, pid) AS pos FROM ({sql}) AS g"
                   f") AS ranked WHERE pos <= {n} ORDER BY {group}, pos")
            labels.append(f"{rank[1]} {n} per {group}")
            return SalesQuery(sql, metric, tuple(dims), ", ".join(labels), None)
        if rank or not any(d in dims for d in ("day", "month", "quarter", "year")):
            direction = "ASC" if rank and rank[1] in ("lowest", "bottom", "fewest", "least") else "DESC"
            sql += f" ORDER BY {metric} {direction}, " + ", ".join(keys)
        else:
            sql += " ORDER BY " + ", ".join(keys)
        if rank and rank[1] != "rank":
            limit = int(rank[2] or (10 if rank[1] in ("top", "bottom") else 1))
            if not 1 <= limit <= 1000:
                raise Unsupported
            sql += f" LIMIT {limit}" + (" OFFSET 1" if ordinal else "")
    return SalesQuery(sql, metric, tuple(dims), ", ".join(labels), limit, include_units)


def describe(rows, info):
    metric = info["metric"]
    title = {"avg_revenue": "Average revenue per transaction",
             "customer_count": "Distinct purchasing customers",
             "product_count": "Distinct products sold",
             "order_count": "Order count (sales rows)"}.get(metric, metric.replace("_", " ").title())
    if info.get("include_units"):
        title = "Total revenue and units"
    header = f"**{title}** ({info['scope']})"
    if not rows or rows[0][metric] is None:
        return header + "\n\nNo matching sales records."
    lines = []
    for row in rows[:10]:
        group = " / ".join(str(row[key]) for key in info["dimensions"])
        value = row[metric]
        formatted = f"{value:,.2f}" if "revenue" in metric else f"{value:,}"
        if info.get("include_units"):
            formatted = f"Revenue {formatted}, units {row['total_units']:,}"
        lines.append(f"- {group} — {formatted}" if group else formatted)
    if (info["dimensions"] == ["month"] and len(rows) == 2 and not info.get("include_units")
            and metric in ("total_units", "total_revenue") and not info.get("capped")
            and rows[0]["month"] < rows[1]["month"]):
        change = rows[1][metric] - rows[0][metric]
        amount = f"{change:+,.2f}" if metric == "total_revenue" else f"{change:+,}"
        lines.append(f"Difference between the two displayed totals: {amount}")
    if ", year to date through " in info["scope"] or ", matched periods " in info["scope"]:
        if len(rows) == 2:
            prior, current = (row[metric] for row in rows)
            delta = current - prior
            pct = f" ({delta / prior:+.2%})" if prior else " (percentage unavailable from a zero base)"
            lines.append(f"Year-over-year change {delta:+,.2f}" + pct)
        else:
            lines.append("One comparison period has no records. Change is unavailable.")
    if len(rows) > 10:
        lines.append(f"Showing 10 of {len(rows)} returned groups.")
    if info.get("capped"):
        lines.append("The query reached the configured row limit. Narrow the period to check remaining groups.")
    return header + "\n\n" + "\n".join(lines)
