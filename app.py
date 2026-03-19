import streamlit as st
import requests
import json
import time
import os
import shutil
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# --- CONFIGURATION & STYLING ---
st.set_page_config(page_title="Strava.cz AI Automat", page_icon="🍱", layout="wide")

st.markdown("""
    <style>
    .main {
        background: linear-gradient(135deg, #0e1117 0%, #1a1d23 100%);
    }
    .stButton>button {
        width: 100%;
        border-radius: 10px;
        height: 3em;
        background-color: #FF6B35;
        color: white;
        font-weight: bold;
        transition: all 0.3s ease;
    }
    .stButton>button:hover {
        background-color: #FF8E61;
        transform: translateY(-2px);
        box-shadow: 0 4px 12px rgba(255,107,53,0.3);
    }
    .status-box {
        padding: 20px;
        border-radius: 15px;
        background-color: #1A1D23;
        border: 1px solid #333;
        margin-bottom: 20px;
    }
    </style>
    """, unsafe_allow_html=True)

# --- SELENIUM HELPER ---
def _find_system_binary(names):
    """Find a system binary by trying multiple common names/paths."""
    for name in names:
        path = shutil.which(name)
        if path:
            return path
    # Common Linux paths
    for path in ["/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"]:
        if os.path.isfile(path):
            return path
    return None

def _find_system_chromedriver():
    """Find system-installed chromedriver."""
    for name in ["chromedriver", "chromium-driver"]:
        path = shutil.which(name)
        if path:
            return path
    for path in ["/usr/bin/chromedriver", "/usr/lib/chromium/chromedriver", 
                 "/usr/lib/chromium-browser/chromedriver"]:
        if os.path.isfile(path):
            return path
    return None

def get_driver():
    options = Options()
    options.add_argument("--headless")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-extensions")
    options.add_argument("--disable-software-rasterizer")
    options.add_argument("--single-process")
    options.add_argument("--window-size=1920,1080")
    
    # User-Agent to avoid detection
    options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36")
    
    try:
        # Strategy 1: Use system-installed Chromium + chromedriver (Streamlit Cloud)
        chrome_bin = _find_system_binary(["chromium", "chromium-browser", "google-chrome"])
        chromedriver_bin = _find_system_chromedriver()
        
        if chrome_bin and chromedriver_bin:
            options.binary_location = chrome_bin
            service = Service(executable_path=chromedriver_bin)
            driver = webdriver.Chrome(service=service, options=options)
            return driver
        
        # Strategy 2: Fallback to webdriver-manager (local development)
        from webdriver_manager.chrome import ChromeDriverManager
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=options)
        return driver
    except Exception as e:
        st.error(f"Nepodařilo se spustit prohlížeč: {e}")
        return None

# --- CORE LOGIC ---
class StravaBot:
    def __init__(self, zarizeni, uzivatel, heslo):
        self.zarizeni = zarizeni
        self.uzivatel = uzivatel
        self.heslo = heslo
        self.driver = None

    def login(self):
        self.driver = get_driver()
        if not self.driver:
            return False, "Nepodařilo se spustit prohlížeč."
        
        try:
            self.driver.get("https://www.strava.cz/strava/stravnik/prihlaseni")
            wait = WebDriverWait(self.driver, 15)
            
            # Real Strava.cz uses dynamic IDs — use placeholder-based selectors
            wait.until(EC.presence_of_element_located(
                (By.CSS_SELECTOR, "input[placeholder='Číslo jídelny']")
            )).send_keys(self.zarizeni)
            
            self.driver.find_element(
                By.CSS_SELECTOR, "input[placeholder='Uživatel']"
            ).send_keys(self.uzivatel)
            
            self.driver.find_element(
                By.CSS_SELECTOR, "input[placeholder='Heslo']"
            ).send_keys(self.heslo)
            
            # Click "Přihlásit se" button (found by its span text)
            login_btn = self.driver.find_element(
                By.XPATH, "//button[.//span[text()='Přihlásit se']]"
            )
            self.driver.execute_script("arguments[0].click();", login_btn)
            
            # Wait for navigation / check result
            time.sleep(3)
            
            # Check for error alerts on page
            error_elements = self.driver.find_elements(
                By.CSS_SELECTOR, "[role='alert'], .text-red-500, .text-danger"
            )
            for el in error_elements:
                if el.text.strip():
                    return False, f"Chyba přihlášení: {el.text.strip()}"
            
            # If still on login page
            if "prihlaseni" in self.driver.current_url:
                return False, "Chybné přihlašovací údaje nebo nedostupný web."
            
            return True, "Přihlášení úspěšné."
        except Exception as e:
            return False, f"Chyba při přihlašování: {str(e)}"

    def get_weekly_menu(self):
        try:
            wait = WebDriverWait(self.driver, 15)
            
            # Try to navigate to orders/menu section
            # Look for common navigation patterns on Strava.cz
            nav_selectors = [
                "//a[contains(text(), 'Objednávky')]",
                "//a[contains(text(), 'Jídelníček')]",
                "//a[contains(@href, 'objednavky')]",
                "//a[contains(@href, 'jidelnicek')]",
                "//button[contains(text(), 'Objednávky')]",
            ]
            
            navigated = False
            for selector in nav_selectors:
                try:
                    link = wait.until(EC.element_to_be_clickable((By.XPATH, selector)))
                    self.driver.execute_script("arguments[0].click();", link)
                    navigated = True
                    time.sleep(2)
                    break
                except:
                    continue
            
            if not navigated:
                # Maybe we're already on the menu page after login
                pass
            
            # Wait for content to load
            time.sleep(3)
            
            # Generic scraping: find day sections and their meals
            # The site structure varies — try multiple strategies
            menu_data = {}
            scraped_text = ""
            
            page_html = self.driver.page_source
            
            # Strategy 1: Look for table rows or card-based day layouts
            # Find all elements that look like day headers + meal lists
            day_containers = self.driver.find_elements(
                By.XPATH, 
                "//*[contains(@class, 'day') or contains(@class, 'den') "
                "or contains(@class, 'row') or contains(@class, 'card')]"
            )
            
            # Strategy 2: Find all radio buttons / checkboxes (meal selectors)
            all_inputs = self.driver.find_elements(
                By.CSS_SELECTOR, 
                "input[type='radio'], input[type='checkbox']"
            )
            
            # Strategy 3: Parse page text by looking for day names
            czech_days = ['Pondělí', 'Úterý', 'Středa', 'Čtvrtek', 'Pátek', 'Sobota', 'Neděle']
            
            # Use JavaScript to extract structured data from the page
            menu_js = self.driver.execute_script("""
                let result = {};
                let currentDay = null;
                
                // Find all text nodes and inputs on the page
                let allElements = document.querySelectorAll('*');
                let days = ['Pondělí', 'Úterý', 'Středa', 'Čtvrtek', 'Pátek', 'Sobota', 'Neděle'];
                
                for (let el of allElements) {
                    let text = el.innerText || el.textContent || '';
                    text = text.trim();
                    
                    // Check if this element is a day header
                    for (let day of days) {
                        if (text.startsWith(day) && text.length < 30) {
                            currentDay = text;
                            if (!result[currentDay]) result[currentDay] = [];
                        }
                    }
                    
                    // Check if element is a meal option (has input nearby)
                    let input = el.querySelector('input[type="radio"], input[type="checkbox"]');
                    if (input && currentDay) {
                        let mealText = el.innerText.replace(/\\s+/g, ' ').trim();
                        if (mealText.length > 5 && mealText.length < 200) {
                            let xpath = '';
                            try {
                                // Generate a unique CSS selector for the input
                                xpath = input.name + '|||' + input.value;
                            } catch(e) {}
                            result[currentDay].push({
                                name: mealText,
                                input_name: input.name || '',
                                input_value: input.value || '',
                                input_type: input.type || '',
                                input_id: input.id || '',
                                is_checked: input.checked
                            });
                        }
                    }
                }
                return result;
            """)
            
            if menu_js and len(menu_js) > 0:
                menu_data = menu_js
                for day, meals in menu_js.items():
                    scraped_text += f"\n{day}:\n"
                    for i, m in enumerate(meals):
                        scraped_text += f"  - Oběd {i+1}: {m['name']}\n"
            else:
                # Fallback: just grab all visible text
                body_text = self.driver.find_element(By.TAG_NAME, "body").text
                scraped_text = body_text
                # Create a basic structure
                menu_data = {"raw_text": body_text}
            
            if not scraped_text.strip():
                return None, "Jídelníček je prázdný nebo se nepodařilo načíst data."
            
            return menu_data, scraped_text
        except Exception as e:
            return None, f"Chyba při načítání jídelníčku: {str(e)}"

    def place_orders(self, choices, menu_data):
        try:
            # choices format: {'Pondělí 20.3.': 'Kuřecí plátek...'}
            selected_count = 0
            
            for day, chosen_meal_name in choices.items():
                if day in menu_data and isinstance(menu_data[day], list):
                    for meal in menu_data[day]:
                        # Fuzzy match: check if chosen name is substring or vice versa
                        meal_name = meal.get('name', '')
                        if (chosen_meal_name.lower() in meal_name.lower() 
                            or meal_name.lower() in chosen_meal_name.lower()):
                            
                            # Try to find and click the input element
                            input_found = False
                            
                            # Method 1: By ID (if available)
                            if meal.get('input_id'):
                                try:
                                    el = self.driver.find_element(By.ID, meal['input_id'])
                                    self.driver.execute_script("arguments[0].click();", el)
                                    input_found = True
                                except:
                                    pass
                            
                            # Method 2: By name + value
                            if not input_found and meal.get('input_name'):
                                try:
                                    selector = f"input[name='{meal['input_name']}'][value='{meal['input_value']}']"
                                    el = self.driver.find_element(By.CSS_SELECTOR, selector)
                                    self.driver.execute_script("arguments[0].click();", el)
                                    input_found = True
                                except:
                                    pass
                            
                            # Method 3: By XPath text match
                            if not input_found:
                                try:
                                    short_name = chosen_meal_name[:30]
                                    xpath = f"//*[contains(text(), '{short_name}')]/ancestor::*//input[@type='radio' or @type='checkbox']"
                                    el = self.driver.find_element(By.XPATH, xpath)
                                    self.driver.execute_script("arguments[0].click();", el)
                                    input_found = True
                                except:
                                    pass
                            
                            if input_found:
                                selected_count += 1
                            break
            
            if selected_count == 0:
                return False, "Nepodařilo se vybrat žádné jídlo. Struktura stránky se mohla změnit."
            
            # Submit orders — try multiple selectors for the submit button
            submit_selectors = [
                (By.XPATH, "//button[.//span[text()='Odeslat']]"),
                (By.XPATH, "//button[contains(text(), 'Odeslat')]"),
                (By.XPATH, "//button[contains(text(), 'Uložit')]"),
                (By.XPATH, "//input[@type='submit']"),
                (By.CSS_SELECTOR, "button[type='submit']"),
                (By.CSS_SELECTOR, "button.bg-primary"),
            ]
            
            submitted = False
            for by, selector in submit_selectors:
                try:
                    btn = self.driver.find_element(by, selector)
                    self.driver.execute_script("arguments[0].click();", btn)
                    submitted = True
                    break
                except:
                    continue
            
            if not submitted:
                return False, f"Vybráno {selected_count} jídel, ale nepodařilo se najít tlačítko Odeslat."
            
            time.sleep(3)
            return True, f"Objednávka úspěšně odeslána! Vybráno {selected_count} jídel."
        except Exception as e:
            return False, f"Chyba při odesílání objednávky: {str(e)}"

    def close(self):
        if self.driver:
            self.driver.quit()

# --- AI INTEGRATION ---
def get_ai_choices(api_key, menu_text):
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    prompt = f"""Jsi nutriční poradce. Z dodaného seznamu jídel na celý týden vyber pro každý den právě jedno jídlo, které je nejzdravější/nejchutnější. 
    Pokud je u dne jen jedno jídlo, vyber ho.
    Seznam jídel:
    {menu_text}
    
    Odpověz striktně ve formátu JSON: {{"Pondělí 20.3.": "Přesný název jídla", ...}}. Klíčem musí být přesný název dne/datumu ze seznamu."""

    data = {
        "model": "google/gemini-2.0-flash-lite-preview-02-05:free",
        "messages": [{"role": "user", "content": prompt}]
    }
    
    try:
        response = requests.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=data)
        result = response.json()
        content = result['choices'][0]['message']['content']
        # Extract JSON if AI wrapped it in markdown
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()
        
        return json.loads(content)
    except Exception as e:
        st.error(f"Chyba AI: {e}")
        return None

# --- UI INTERFACE ---
st.title("🍱 Strava.cz AI Automat")
st.markdown("Chytrý asistent pro automatické objednávání obědů.")

# Sidebar
with st.sidebar:
    st.header("🔑 Přihlašovací údaje")
    zarizeni = st.text_input("Číslo zařízení (např. 0123)", placeholder="0000")
    uzivatel = st.text_input("Uživatelské jméno")
    heslo = st.text_input("Heslo", type="password")
    api_key = st.text_input("OpenRouter API Key", type="password")
    st.info("Vaše údaje jsou použity pouze pro přihlášení a nikam se neukládají.")

# Session state initialization
if 'menu_data' not in st.session_state:
    st.session_state.menu_data = None
if 'ai_choices' not in st.session_state:
    st.session_state.ai_choices = None
if 'bot' not in st.session_state:
    st.session_state.bot = None

col1, col2 = st.columns(2)

with col1:
    if st.button("1. Načíst a nechat AI vybrat"):
        if not all([zarizeni, uzivatel, heslo, api_key]):
            st.warning("Prosím vyplňte všechny údaje v sidebaru.")
        else:
            with st.status("Pracuji...", expanded=True) as status:
                bot = StravaBot(zarizeni, uzivatel, heslo)
                st.session_state.bot = bot
                
                status.write("Přihlašuji se na Strava.cz...")
                success, msg = bot.login()
                
                if success:
                    status.write("Načítám týdenní menu...")
                    menu_data, menu_text = bot.get_weekly_menu()
                    
                    if menu_data:
                        st.session_state.menu_data = menu_data
                        status.write("AI vybírá nejlepší jídla...")
                        choices = get_ai_choices(api_key, menu_text)
                        
                        if choices:
                            st.session_state.ai_choices = choices
                            status.update(label="Hotovo! AI vybrala jídla.", state="complete")
                        else:
                            status.update(label="Chyba AI.", state="error")
                    else:
                        st.error(menu_text)
                        status.update(label="Chyba načítání menu.", state="error")
                else:
                    st.error(msg)
                    status.update(label="Chyba přihlášení.", state="error")

if st.session_state.ai_choices:
    st.markdown("### 📋 Návrh AI:")
    for day, meal in st.session_state.ai_choices.items():
        st.info(f"**{day}:** {meal}")

with col2:
    if st.button("2. Potvrdit a REÁLNĚ OBJEDNAT"):
        if not st.session_state.ai_choices or not st.session_state.bot:
            st.error("Nejprve musíte nechat AI vybrat jídla (Krok 1).")
        else:
            with st.spinner("Odesílám objednávku na Strava.cz..."):
                success, msg = st.session_state.bot.place_orders(
                    st.session_state.ai_choices, 
                    st.session_state.menu_data
                )
                if success:
                    st.success(msg)
                    st.balloons()
                else:
                    st.error(msg)
            
            # Cleanup
            st.session_state.bot.close()
            st.session_state.bot = None

# Footer documentation
st.divider()
with st.expander("ℹ️ Jak to funguje?"):
    st.write("""
    1. **Scraping**: Aplikace se pomocí Selenium přihlásí na váš účet.
    2. **Analýza**: Stáhne texty všech dostupných jídel pro aktuální objednávkové období.
    3. **AI Rozhodování**: Seznam pošle modelu Gemini přes OpenRouter, který vybere jedno jídlo pro každý den.
    4. **Automatizace**: Po vašem potvrzení skript 'zaklikne' vybraná jídla a stiskne tlačítko Odeslat.
    """)
