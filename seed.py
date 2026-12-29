"""Demo data. Dates are relative to today so the demo always looks current.

Usage:  python seed.py            (adds demo data only if the database is empty)
        python seed.py --reset    (wipes the database, then loads demo data)
"""
import sys
from datetime import date, datetime, timedelta

import db


def _d(days):
    return (date.today() + timedelta(days=days)).isoformat()


def _ts(days_ago, hour=9, minute=0):
    d = datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0) - timedelta(days=days_ago)
    return d.strftime("%Y-%m-%d %H:%M:%S")


# name, phone, email, address, service, description, source, value, status, follow_up(days from today), notes, created days ago
LEADS = [
    ("Margaret Holloway", "(555) 214-0187", "m.holloway@example.com", "412 Maple Ridge Dr, Springfield",
     "HVAC", "Central AC stopped cooling. 15-year-old unit, probably needs full replacement.", "Google", 8400,
     "Estimate Sent", -2, "Wants a 16 SEER unit. Comparing with one other quote.", 9),
    ("Daniel Reyes", "(555) 330-4412", "dreyes@example.com", "88 Cedar Lane, Springfield",
     "Plumbing", "Water heater leaking from the base. 50 gal tank in the garage.", "Referral", 1850,
     "Won", None, "Installed 50 gal tank. Left 5-star review.", 21),
    ("Priya Natarajan", "(555) 908-2275", "priya.n@example.com", "1507 Willow Creek Ct, Oakdale",
     "Roofing", "Storm damage, missing shingles on the north slope and a leak in the hallway ceiling.", "Facebook", 12750,
     "Estimate Scheduled", 0, "Estimate appointment set for Thursday 10am. Insurance claim in progress.", 3),
    ("Tom & Linda Brewster", "(555) 641-7730", "brewsters@example.com", "27 Orchard Way, Oakdale",
     "Remodeling", "Kitchen remodel: new cabinets, quartz counters, move the sink to the island.", "Referral", 38500,
     "Estimate Sent", 3, "Very serious. Budget around $40k. Needs design drawings.", 14),
    ("Harold Jenkins", "(555) 477-9081", "", "903 Birch St, Springfield",
     "Plumbing", "Kitchen drain keeps clogging. Snaked it twice already.", "Google", 420,
     "New", -1, "Left voicemail Monday. Try again.", 2),
    ("Sofia Marquez", "(555) 702-3318", "sofia.marquez@example.com", "5521 Lakeview Blvd, Riverton",
     "Electrical", "Wants 200A panel upgrade and EV charger installed in garage.", "Website", 5200,
     "Contacted", 1, "Needs permit. Asked for photos of the existing panel.", 5),
    ("Greg Patterson", "(555) 119-6604", "gpatterson@example.com", "310 Sycamore Ave, Riverton",
     "HVAC", "Furnace making a banging noise at startup. No heat in the upstairs.", "Phone call", 650,
     "Won", None, "Repair completed: ignitor and blower motor. Offered maintenance plan.", 30),
    ("Angela Whitfield", "(555) 862-5509", "angela.w@example.com", "74 Harbor View Rd, Springfield",
     "Roofing", "Full roof replacement, 2,400 sq ft, architectural shingles.", "Google", 16900,
     "Follow-up", -4, "Said she would decide after talking with her husband. Quote good for 30 days.", 18),
    ("Marcus Bell", "(555) 275-8843", "marcus.bell@example.com", "2200 Pine Hollow Rd, Oakdale",
     "HVAC", "Wants a ductless mini-split added in the converted garage office.", "Nextdoor", 4300,
     "Lost", None, "Went with a cheaper competitor. Revisit next spring.", 25),
    ("Rachel Kim", "(555) 538-1126", "rkim@example.com", "18 Elm Park Terrace, Riverton",
     "Remodeling", "Primary bathroom remodel: walk-in shower, double vanity, heated floors.", "Yelp", 21400,
     "Contacted", 2, "Sent portfolio. Wants to start before the holidays.", 6),
    ("Walter Dobbs", "(555) 906-3371", "", "640 River Rd, Springfield",
     "Plumbing", "Burst pipe in the basement. Emergency shutoff done by the homeowner.", "Phone call", 2300,
     "Won", None, "Emergency repair done same day. Repiped 12 ft of copper.", 12),
    ("Elena Vasquez", "(555) 384-6620", "elena.v@example.com", "9 Magnolia Pl, Oakdale",
     "Electrical", "Flickering lights in the living room and two dead outlets.", "Referral", 780,
     "New", 0, "Called this morning. Wants someone out this week.", 0),
    ("Brian Callahan", "(555) 447-2098", "bcallahan@example.com", "1180 Summit Dr, Riverton",
     "Roofing", "Small leak around the chimney flashing.", "Yard sign", 950,
     "Estimate Scheduled", 4, "Estimate booked for next Monday.", 4),
    ("Denise Okafor", "(555) 621-7745", "denise.okafor@example.com", "233 Greenbriar Ln, Springfield",
     "HVAC", "Annual maintenance + duct cleaning. Allergies in the family.", "Website", 480,
     "Contacted", -3, "Quoted $480 for tune-up and duct cleaning. Waiting on callback.", 8),
    ("Carlos Mendoza", "(555) 790-1534", "", "47 Quarry Rd, Oakdale",
     "Plumbing", "Wants to replace old galvanized pipes throughout the house. Whole-home repipe.", "Referral", 9800,
     "Estimate Sent", 5, "Two-story, 1960s home. Estimate delivered by email.", 11),
    ("Janet Sorensen", "(555) 253-9017", "jsorensen@example.com", "602 Aspen Ct, Riverton",
     "Remodeling", "Finish the basement: bedroom, bath, and family room.", "Facebook", 46000,
     "Lost", None, "Project postponed due to financing. Follow up in January.", 40),
    ("Victor Alvarez", "(555) 884-2260", "valvarez@example.com", "3 Foxglove Way, Springfield",
     "HVAC", "AC compressor not turning on. Unit is 6 years old, still under warranty.", "Google", 1150,
     "Won", None, "Warranty repair + labor charge. Signed up for annual maintenance.", 16),
    ("Nicole Fairbanks", "(555) 316-7782", "nicole.f@example.com", "815 Heron Pt, Riverton",
     "Electrical", "Rewire 1950s kitchen and add recessed lighting.", "Referral", 3600,
     "Follow-up", 0, "Likes the quote. Wants to confirm timeline with contractor.", 13),
    ("Tyrone Maddox", "(555) 472-9915", "tmaddox@example.com", "1420 Industrial Pkwy, Riverton",
     "Auto Repair", "Brake grinding noise and the check-engine light is on. 2017 Silverado.", "Google", 1180,
     "Contacted", 1, "Quoted pads, rotors and a diagnostic. Waiting on his approval.", 3),
    ("Beth Lindqvist", "(555) 618-3340", "beth.l@example.com", "56 Dogwood Ct, Springfield",
     "Cleaning", "Weekly house cleaning, 3 bed / 2 bath. Wants a recurring plan.", "Referral", 3120,
     "Estimate Sent", 2, "Quote is $260 per month-week plan. Comparing two companies.", 5),
    ("Raymond Foley", "(555) 290-7781", "", "700 Fairway Dr, Oakdale",
     "Landscaping", "Spring cleanup, new mulch beds, and a small paver patio.", "Nextdoor", 6400,
     "New", 0, "Submitted a quote request online this morning.", 0),
]

# (lead index, type, note, days ago, hour)
ACTIVITIES = [
    (0, "Phone call", "Spoke with Margaret about the failing AC. Booked on-site estimate.", 8, 10),
    (0, "Appointment", "On-site estimate done. Measured and checked ductwork.", 6, 14),
    (0, "Estimate", "Sent $8,400 estimate for 16 SEER system, installed.", 5, 9),
    (0, "Email", "Followed up by email. She is comparing one other quote.", 3, 11),
    (1, "Phone call", "Emergency call. Scheduled tech for next morning.", 21, 8),
    (1, "Estimate", "Quoted $1,850 for a 50 gal replacement.", 20, 10),
    (1, "Note", "Job complete. Customer left 5-star review.", 18, 16),
    (2, "Text", "Sent photos of roof damage. Insurance adjuster visit pending.", 2, 15),
    (2, "Appointment", "Estimate appointment set for Thursday 10am.", 1, 9),
    (3, "Appointment", "Walked the kitchen with the Brewsters, took measurements.", 12, 13),
    (3, "Estimate", "Sent design proposal and $38,500 estimate.", 8, 11),
    (3, "Phone call", "Linda called with questions about cabinet finishes.", 4, 15),
    (4, "Phone call", "Left voicemail. No answer.", 1, 9),
    (5, "Phone call", "Discussed panel upgrade scope. Requested photos.", 4, 11),
    (5, "Email", "Emailed permit checklist.", 2, 10),
    (7, "Estimate", "Sent $16,900 roof replacement estimate.", 16, 10),
    (7, "Phone call", "Angela said she would talk with her husband.", 8, 14),
    (7, "Text", "Quick text to check in. No reply yet.", 4, 9),
    (8, "Phone call", "Told Marcus we could not match competitor's price.", 25, 15),
    (9, "Email", "Sent bathroom remodel portfolio.", 5, 10),
    (9, "Phone call", "Rachel wants to start before the holidays.", 3, 16),
    (10, "Note", "Repiped 12 ft of copper. Paid in full.", 12, 17),
    (11, "Phone call", "Elena called about flickering lights. Wants a visit this week.", 0, 8),
    (12, "Appointment", "Estimate booked for next Monday at 9am.", 3, 13),
    (13, "Estimate", "Quoted $480 for tune-up and duct cleaning.", 6, 11),
    (14, "Email", "Emailed whole-home repipe estimate.", 4, 10),
    (14, "Phone call", "Carlos confirmed he received it. Will review this week.", 2, 14),
    (16, "Note", "Warranty repair done. Enrolled in annual maintenance plan.", 16, 15),
    (17, "Estimate", "Sent kitchen rewire estimate for $3,600.", 6, 10),
    (17, "Text", "Nicole texted that she likes the quote.", 1, 18),
    (18, "Phone call", "Walked through brake diagnostic results by phone.", 3, 13),
    (18, "Estimate", "Sent $1,180 estimate for pads, rotors and diagnostic.", 2, 9),
    (19, "Appointment", "Walkthrough of the house done. Measured rooms.", 5, 11),
    (19, "Estimate", "Sent recurring cleaning plan quote.", 4, 15),
    (20, "Note", "Online quote request received. Needs a call back.", 0, 7),
]


def seed(conn):
    idx = {}
    for i, row in enumerate(LEADS):
        (name, phone, email, address, service, desc, source, value, status, fu, notes, ago) = row
        data = dict(name=name, phone=phone, email=email, address=address, service=service,
                    description=desc, source=source, value=float(value), status=status,
                    follow_up=_d(fu) if fu is not None else None, notes=notes)
        idx[i] = db.create_lead(conn, data, created_at=_ts(ago, 9, 0))
    for li, type_, note, ago, hour in ACTIVITIES:
        conn.execute("INSERT INTO activities (lead_id, type, note, created_at) VALUES (?,?,?,?)",
                     (idx[li], type_, note, _ts(ago, hour, 15)))
    conn.commit()


def seed_if_empty(conn):
    if conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == 0:
        seed(conn)
        return True
    return False


if __name__ == "__main__":
    conn = db.connect()
    if "--reset" in sys.argv:
        conn.executescript("DROP TABLE IF EXISTS activities; DROP TABLE IF EXISTS leads;")
    db.init_db(conn)
    print("Demo data loaded." if seed_if_empty(conn) else "Database already has data (use --reset to wipe).")
