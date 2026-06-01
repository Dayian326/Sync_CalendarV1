import datetime
import re
import os
import getpass
import time
import requests
from bs4 import BeautifulSoup
import win32com.client

# Selenium imports for browser automation
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

# Configuration
LOGIN_URL = 'https://simcenter.uhmc.sunysb.edu/sims/htdocs/login.php' # Typical login URL
CALENDAR_BASE_URL = 'https://simcenter.uhmc.sunysb.edu/sims/htdocs/calendar.php'

# Prompt the user for which month they want to scan
print("\n--- CALENDAR SYNC SETUP ---")
user_input = input("Enter the month to sync (e.g., 'April', 'May') or press Enter for current month: ").strip()

if not user_input:
    target_month = datetime.datetime.now().strftime("%Y-%m")
else:
    try:
        # Try to parse the full month name (e.g., "April")
        parsed_month = datetime.datetime.strptime(user_input, "%B").month
        current_year = datetime.datetime.now().year
        target_month = f"{current_year}-{parsed_month:02d}"
    except ValueError:
        try:
            # Allow for 3-letter abbreviation (e.g., "Apr")
            parsed_month = datetime.datetime.strptime(user_input, "%b").month
            current_year = datetime.datetime.now().year
            target_month = f"{current_year}-{parsed_month:02d}"
        except ValueError:
            print(f"Could not recognize '{user_input}' as a month. Defaulting to current month.")
            target_month = datetime.datetime.now().strftime("%Y-%m")

# Build the final URL (e.g., calendar.php?ym=2026-05)
CALENDAR_URL = f"{CALENDAR_BASE_URL}?ym={target_month}"

# No longer prompting here because you will type them directly into Chrome!

# Prompt for the name to search for in the calendar
name_input = input("Enter your name as it appears on the SIM Center calendar (e.g., 'Dayian Nadeem'): ").strip()
MY_NAME = name_input if name_input else "Dayian Nadeem"

def login_and_get_session():
    print("Launching invisible browser (Selenium)...")
    
    # Set up Chrome so we can automate it
    options = webdriver.ChromeOptions()
    options.add_experimental_option('excludeSwitches', ['enable-logging'])
    
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    
    try:
        print(f"Navigating to {LOGIN_URL}...")
        driver.get(LOGIN_URL)
        
        print("\n=======================================================")
        print("          *** WAITING FOR YOU TO LOG IN ***            ")
        print("Please type your username and password into the Chrome ")
        print("window and click Login. I will wait until you succeed.")
        print("=======================================================\n")
        
        # Wait up to 5 minutes (300 seconds) for the URL to change from login.php
        wait = WebDriverWait(driver, 300)
        wait.until(lambda d: "login.php" not in d.current_url.lower())
        
        print(f"Login detected! Transitioning to background session...")
        
        # Start a Requests Session for faster data retrieval
        session = requests.Session()
        
        # Extract the cookies from the authenticated Chrome browser and copy them into `requests`
        for cookie in driver.get_cookies():
            session.cookies.set(cookie['name'], cookie['value'])
            
        driver.quit()
        return session
        
    except Exception as e:
        print(f"An error occurred during browser automation: {e}")
        driver.quit()
        return None

def fetch_and_parse_events(session):
    print("Fetching main calendar page...")
    cal_response = session.get(CALENDAR_URL)
    soup = BeautifulSoup(cal_response.text, 'html.parser')
    
    my_events = []
    
    # Step 1: Find all days that have events
    # They are stored as links to detail.php?ymd=YYYY-MM-DD
    day_link_elements = soup.find_all('a', href=re.compile(r'detail\.php\?ymd='))
    
    # Extract just the raw 'detail.php?ymd=X' links and remove duplicates
    day_urls = list(set([a.get('href') for a in day_link_elements]))
    
    print(f"\nDiscovered {len(day_urls)} active days on the calendar grid. Starting deep dive...")
    
    # Step 2: Iterate through every single day
    for day_link in day_urls:
        date_match = re.search(r'ymd=(\d{4}-\d{2}-\d{2})', day_link)
        if not date_match:
            continue
        date_str = date_match.group(1)
        
        day_full_url = f"https://simcenter.uhmc.sunysb.edu/sims/htdocs/{day_link}"
        day_res = session.get(day_full_url)
        day_soup = BeautifulSoup(day_res.text, 'html.parser')
        
        # Find all event rows in the 'detail.php' table
        rows = day_soup.select('table.table-striped tbody tr')
        
        # Step 3: Iterate through all events scheduled for that day
        for row in rows:
            cols = row.find_all('td')
            if len(cols) < 6:
                continue
            
            # The 6th column (index 5) contains the "Details" button linking to view_event.php
            details_link_element = cols[5].find('a', href=re.compile(r'view_event\.php\?eid='))
            if not details_link_element:
                continue
                
            event_url_suffix = details_link_element['href']
            event_full_url = f"https://simcenter.uhmc.sunysb.edu/sims/htdocs/{event_url_suffix}"
            
            # FASTEST SEARCH METHOD: Fetch the raw HTML of the event page and do a quick word check
            # If your name isn't anywhere in the HTML, we skip parsing it entirely and move on!
            event_res = session.get(event_full_url)
            
            if MY_NAME.lower() not in event_res.text.lower():
                continue # Skip! Don't even waste time looking at it.
            
            # ==========================================
            # If it reaches here, YOUR NAME IS LISTED!!
            # ==========================================
            
            # Parse the basic details out from the *Day Page* table because it's nicely formatted there
            time_str = cols[0].get_text(strip=True)        # "8:30am - 12:00pm"
            event_name = cols[1].get_text(strip=True)      # "SHH Ultrasound..."
            rooms = cols[2].get_text(separator=', ', strip=True)  # "Exam 13, Exam 14..."
            event_type = cols[3].get_text(strip=True)      # "Hybrid Skills"
            
            print(f"--> Found you in '{event_name}' on {date_str}.")
            
            # Parse the deep details out of the *Event Page* we just downloaded
            event_soup = BeautifulSoup(event_res.text, 'html.parser')
            
            # We convert the entire page into a list of its raw text elements sequentially
            text_parts = list(event_soup.stripped_strings)
            
            contact = "Not Specified"
            assigned_staff = "Not Specified"
            secondary_staff = "Not Specified"
            
            # The page formats staff as single strings: "Primary - Dayian Nadeem", "Secondary - Jodi Mardenfeld"
            for i, part in enumerate(text_parts):
                clean = part.strip()
                if clean == "Contact" and i + 1 < len(text_parts):
                    contact = text_parts[i+1].strip()
                elif clean.lower().startswith("primary -"):
                    assigned_staff = clean.split("-", 1)[1].strip()
                elif clean.lower().startswith("secondary -"):
                    secondary_staff = clean.split("-", 1)[1].strip()
            
            # Determine the user's role in this event
            if MY_NAME.lower() in assigned_staff.lower():
                role = "Primary"
            elif MY_NAME.lower() in secondary_staff.lower():
                role = "Secondary"
            else:
                role = "Unknown"

            # Now we combine the Time and Date into actual Datetime objects for Outlook
            start_time = datetime.datetime.now()
            end_time = datetime.datetime.now()
            try:
                # "8:30am - 12:00pm" -> split by "-"
                t_parts = time_str.split('-')
                if len(t_parts) == 2:
                    s_str = t_parts[0].strip().upper() # "8:30AM"
                    e_str = t_parts[1].strip().upper() # "12:00PM"
                    start_time = datetime.datetime.strptime(f"{date_str} {s_str}", "%Y-%m-%d %I:%M%p")
                    end_time = datetime.datetime.strptime(f"{date_str} {e_str}", "%Y-%m-%d %I:%M%p")
            except ValueError:
                    print(f"Warning: Could not parse time exactly for '{event_name}: {time_str}'. Defaulting.")
            
            # Format the body of the Outlook Event
            body = (
                f"Type: {event_type}\n"
                f"Rooms: {rooms}\n"
                f"Contact (Doctor): {contact}\n"
                f"Primary Staff: {assigned_staff}\n"
                f"Secondary Staff: {secondary_staff}\n\n"
                f"Link: {event_full_url}"
            )
            
            my_events.append({
                'name': event_name,
                'start': start_time,
                'end': end_time,
                'location': rooms,
                'body': body,
                'role': role
            })
            
    return my_events

def display_events(events):
    print(f"\nFound {len(events)} assigned events:")
    for evt in events:
        print(f"- {evt['name']} at {evt['start']}")

def add_to_outlook(events):
    print(f"\nAdding {len(events)} events to Outlook...")
    outlook = win32com.client.Dispatch("Outlook.Application")
    namespace = outlook.GetNamespace("MAPI")

    # Enforce consistent category colors for all users (Orange = Primary, Blue = Secondary)
    CATEGORY_COLORS = {
        "SIM - Primary":   5,  # olCategoryColorOrange
        "SIM - Secondary": 8,  # olCategoryColorBlue
    }
    existing_categories = {cat.Name: cat for cat in namespace.Categories}
    for cat_name, cat_color in CATEGORY_COLORS.items():
        if cat_name in existing_categories:
            existing_categories[cat_name].Color = cat_color  # Update color if already exists
        else:
            namespace.Categories.Add(cat_name, cat_color)    # Create if missing

    calendar = namespace.GetDefaultFolder(9) # olFolderCalendar
    items = calendar.Items
    items.IncludeRecurrences = True
    items.Sort("[Start]")
    
    # Restrict items to roughly the date range we scraped to speed up search
    min_date = min(evt['start'] for evt in events).strftime("%m/%d/%Y %I:%M %p")
    max_date = (max(evt['end'] for evt in events) + datetime.timedelta(days=1)).strftime("%m/%d/%Y %I:%M %p")
    
    restriction = f"[Start] >= '{min_date}' AND [End] <= '{max_date}'"
    restricted_items = items.Restrict(restriction)
    
    # Build a lookup dictionary of existing events: (Subject, StartTime) -> EntryID
    existing_events = {}
    for item in restricted_items:
        try:
            start_str = item.Start.strftime("%Y-%m-%d %H:%M:%S")
            existing_events[(item.Subject, start_str)] = item.EntryID
        except Exception:
            pass

    added_count = 0
    updated_count = 0
    
    for evt in events:
        try:
            evt_start_str = evt['start'].strftime("%Y-%m-%d %H:%M:%S")
            key = (evt['name'], evt_start_str)

            if key in existing_events:
                # Re-fetch the item fresh by EntryID for reliable COM access
                appointment = namespace.GetItemFromID(existing_events[key])
                appointment.Body = evt['body']
                appointment.Location = evt['location']
                if evt['role'] == "Primary":
                    appointment.Categories = "SIM - Primary"
                elif evt['role'] == "Secondary":
                    appointment.Categories = "SIM - Secondary"
                else:
                    appointment.Categories = ""
                appointment.Save()
                print(f"Updated: '{evt['name']}' [{evt['role']}]")
                updated_count += 1
                continue

            # 1 corresponds to olAppointmentItem
            appointment = outlook.CreateItem(1) 
            appointment.MeetingStatus = 0 # 0 = olNonMeeting (Ensures it NEVER sends an invite/notification to anyone!)
            appointment.Start = evt_start_str
            appointment.End = evt['end'].strftime("%Y-%m-%d %H:%M:%S")
            appointment.Subject = evt['name']
            appointment.Body = evt['body']
            appointment.Location = evt['location']
            if evt['role'] == "Primary":
                appointment.Categories = "SIM - Primary"
            elif evt['role'] == "Secondary":
                appointment.Categories = "SIM - Secondary"

            # Save the event to your Outlook calendar
            appointment.Save()
            print(f"Added: '{evt['name']}'")
            added_count += 1
            
        except Exception as e:
            print(f"Failed to process '{evt['name']}': {e}")
            
    print(f"\n--- SYNC COMPLETE ---")
    print(f"Items Added:   {added_count}")
    print(f"Items Updated: {updated_count}")

if __name__ == "__main__":
    requests_session = login_and_get_session()
    
    if requests_session:
        my_events = fetch_and_parse_events(requests_session)
        
        if my_events:
            display_events(my_events)
            add_to_outlook(my_events)
        else:
            print("No new events found matching your criteria.")
