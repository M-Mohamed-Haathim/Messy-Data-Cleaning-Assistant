"""Generate the synthetic messy_contacts.csv (no real people - random name combinations). Seeded, so reproducible."""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

random.seed(42)
FIRST = ["Arun", "Divya", "Karthik", "Meena", "Suresh", "Priya", "Vignesh", "Lakshmi", "Ramesh", "Anitha", "Naveen",
         "Kavitha", "Prakash", "Deepa", "Manoj", "Swathi", "Harish", "Nithya", "Gokul", "Revathi", "Sanjay", "Janani"]
LAST = ["Kumar", "Raj", "Sharma", "Iyer", "Nair", "Reddy", "Menon", "Pillai", "Gupta", "Das", "Singh", "Patel", "Rao", "Verma"]
CITIES = {
    "Chennai": ["Chennai"] * 6 + ["chennai", "CHENNAI", "Chenai", "Chennnai", "Chennai "],
    "Bengaluru": ["Bengaluru"] * 4 + ["Bangalore"] * 3 + ["Banglore", "bengaluru", "BANGALORE"],
    "Mumbai": ["Mumbai"] * 4 + ["mumbai", "Mumbay", "MUMBAI"],
    "Delhi": ["Delhi"] * 4 + ["delhi", "Dehli"],
    "Hyderabad": ["Hyderabad"] * 3 + ["Hyderbad", "hyderabad", "Hydrabad"],
    "Pune": ["Pune"] * 3 + ["pune", "PUNE"],
    "Kolkata": ["Kolkata"] * 3 + ["kolkata", "Kolkatta"],
    "Coimbatore": ["Coimbatore"] * 3 + ["coimbatore", "Coimbatore "],
}
DOMAINS = ["gmail.com", "yahoo.com", "outlook.com", "example.org"]


def messy_name(n):
    r = random.random()
    if r < 0.30:
        return n.lower()
    if r < 0.45:
        return n.upper()
    if r < 0.70:
        return "  " + n.replace(" ", "   ") + " " if random.random() < 0.5 else n.replace(" ", "  ") + "  "
    return n


def messy_phone():
    d = str(random.choice("6789")) + "".join(random.choice("0123456789") for _ in range(9))
    r = random.random()
    if r < 0.06:
        return d[:9]            # too short -> invalid
    if r < 0.10:
        return ""               # missing
    return random.choice([d, f"{d[:5]} {d[5:]}", f"+91 {d[:5]} {d[5:]}", f"+91-{d}", f"0{d}", f"{d[:5]}-{d[5:]}", f"({d[:3]}) {d[3:6]}-{d[6:]}"])


def messy_email(name):
    base = name.lower().replace(" ", ".") + str(random.randint(1, 99))
    dom = random.choice(DOMAINS)
    r = random.random()
    if r < 0.04:
        return ""
    if r < 0.14:
        return random.choice([f"{base}.{dom}", f"{base}@", f"{base}@@{dom}", f"{base}@gmail", f"{base} @{dom}", f"@{dom}"])
    if r < 0.30:
        return f"{base}@{dom}".upper() if random.random() < 0.5 else f"{base}@{dom}  "
    return f"{base}@{dom}"


def messy_date():
    d = date(2021, 1, 1) + timedelta(days=random.randint(0, 1400))
    if random.random() < 0.04:
        return ""
    fmt = random.choice(["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%b %d, %Y", "%d.%m.%Y", "%d/%m/%y", "%Y/%m/%d"])
    return d.strftime(fmt)


rows = []
for _ in range(120):
    clean = f"{random.choice(FIRST)} {random.choice(LAST)}"
    city_key = random.choice(list(CITIES))
    rows.append({"full_name": messy_name(clean), "phone": messy_phone(), "email": messy_email(clean),
                 "city": random.choice(CITIES[city_key]) if random.random() > 0.03 else "", "signup_date": messy_date()})

dupes = []
for r in random.sample(rows, 4):                     # exact duplicates
    dupes.append(dict(r))
for r in random.sample(rows, 4):                     # differ only in letter case
    c = dict(r)
    c["full_name"], c["email"], c["city"] = r["full_name"].upper(), r["email"].upper(), r["city"].lower()
    if c != r:
        dupes.append(c)

allrows = rows + dupes
random.shuffle(allrows)
out = Path(__file__).resolve().parents[1] / "data" / "messy_contacts.csv"
with open(out, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["record_id", "full_name", "phone", "email", "city", "signup_date"])
    w.writeheader()
    for i, r in enumerate(allrows, 1):
        w.writerow({"record_id": f"C{i:04d}", **r})
print(f"Wrote {len(allrows)} rows to {out}")
