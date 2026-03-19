import streamlit as st
import requests
import json
import time
import subprocess
import sys
import os

# --- PAGE CONFIG ---
st.set_page_config(page_title="Strava.cz AI Automat", page_icon="🍱", layout="wide")

st.markdown("""
    <style>
    .stButton>button {
        width: 100%;
        border-radius: 10px;
        height: 3.2em;
        background: linear-gradient(90deg, #FF6B35, #FF8E61);
        color: white;
        font-weight: bold;
        font-size: 1rem;
        border: none;
        transition: all 0.3s ease;
        box-shadow: 0 4px 15px rgba(255,107,53,0.3);
    }
    .stButton>button:hover {
        transform: translateY(-2px);
        box-shadow: 0 6px 20px rgba(255,107,53,0.5);
    }
    div[data-testid="stSidebar"] {
        background-color: #1A1D23;
        border-right: 1px solid #333;
    }
    .status-card {
        padding: 16px 20px;
        border-radius: 12px;
        background: #1A1D23;
        border-left: 4px solid #FF6B35;
        margin: 8px 0;
    }
    </style>
""", unsafe_allow_html=True)

# --- ENSURE PLAYWRIGHT IS INSTALLED ---
@st.cache_resource(show_spinner=False)
def install_playwright():
    """Install playwright browsers once per session."""
    try:
        from playwright.sync_api import sync_playwright
        # Try to install chromium browser
        subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            capture_output=True, timeout=120
        )
        return True
    except Exception as e:
        return False

# --- CORE BOT CLASS (Playwright) ---
class StravaBot:
    def __init__(self, zarizeni, uzivatel, heslo):
        self.zarizeni = zarizeni
        self.uzivatel = uzivatel
        self.heslo = heslo
        self.browser = None
        self.page = None
        self.playwright = None

    def _start(self):
        from playwright.sync_api import sync_playwright
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-setuid-sandbox",
            ]
        )
        context = self.browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
            viewport={"width": 1920, "height": 1080}
        )
        self.page = context.new_page()

    def login(self):
        try:
            self._start()
            self.page.goto("https://www.strava.cz/strava/stravnik/prihlaseni", timeout=20000)
            self.page.wait_for_load_state("networkidle", timeout=15000)

            # Fill login form using placeholder selectors (dynamic IDs on this site)
            self.page.get_by_placeholder("Číslo jídelny").fill(self.zarizeni)
            self.page.get_by_placeholder("Uživatel").fill(self.uzivatel)
            self.page.get_by_placeholder("Heslo").fill(self.heslo)

            # Click login button
            self.page.get_by_role("button", name="Přihlásit se").click()
            self.page.wait_for_load_state("networkidle", timeout=15000)

            # Check if still on login page
            if "prihlaseni" in self.page.url:
                # Try to read error message
                error = ""
                for sel in ["[role='alert']", ".text-red-500", ".text-danger", ".error"]:
                    try:
                        el = self.page.locator(sel).first
                        if el.is_visible():
                            error = el.inner_text()
                            break
                    except:
                        pass
                return False, f"Chybné přihlašovací údaje nebo nedostupný web. {error}".strip()

            return True, "Přihlášení úspěšné."
        except Exception as e:
            return False, f"Chyba při přihlašování: {str(e)[:300]}"

    def get_weekly_menu(self):
        try:
            # Try to navigate to orders section
            nav_candidates = [
                lambda: self.page.get_by_role("link", name="Objednávky").click(),
                lambda: self.page.get_by_role("link", name="Jídelníček").click(),
                lambda: self.page.locator("a[href*='objednavky']").first.click(),
                lambda: self.page.locator("a[href*='jidelnicek']").first.click(),
            ]
            for attempt in nav_candidates:
                try:
                    attempt()
                    self.page.wait_for_load_state("networkidle", timeout=8000)
                    break
                except:
                    continue

            time.sleep(2)

            # Extract menu using JavaScript
            menu_js = self.page.evaluate("""
                () => {
                    const result = {};
                    let currentDay = null;
                    const days = ['Pondělí', 'Úterý', 'Středa', 'Čtvrtek', 'Pátek', 'Sobota', 'Neděle'];
                    const all = document.querySelectorAll('*');

                    for (const el of all) {
                        const text = (el.innerText || el.textContent || '').trim();
                        for (const day of days) {
                            if (text.startsWith(day) && text.length < 30 && el.children.length < 3) {
                                currentDay = text;
                                if (!result[currentDay]) result[currentDay] = [];
                            }
                        }
                        const input = el.querySelector('input[type="radio"], input[type="checkbox"]');
                        if (input && currentDay) {
                            const mealText = (el.innerText || '').replace(/\\s+/g, ' ').trim();
                            if (mealText.length > 5 && mealText.length < 200) {
                                result[currentDay].push({
                                    name: mealText,
                                    input_name: input.name || '',
                                    input_value: input.value || '',
                                    input_id: input.id || '',
                                    is_checked: input.checked
                                });
                            }
                        }
                    }
                    return result;
                }
            """)

            scraped_text = ""
            if menu_js and len(menu_js) > 0:
                for day, meals in menu_js.items():
                    scraped_text += f"\n{day}:\n"
                    for i, m in enumerate(meals):
                        scraped_text += f"  - Oběd {i+1}: {m['name']}\n"
            else:
                # Fallback: raw page text
                body = self.page.locator("body").inner_text()
                menu_js = {"raw": body}
                scraped_text = body[:3000]

            if not scraped_text.strip():
                return None, "Jídelníček je prázdný nebo se nepodařilo načíst data."

            return menu_js, scraped_text

        except Exception as e:
            return None, f"Chyba při načítání jídelníčku: {str(e)[:300]}"

    def place_orders(self, choices, menu_data):
        try:
            selected_count = 0

            for day, chosen_meal_name in choices.items():
                if day not in menu_data or not isinstance(menu_data[day], list):
                    continue
                for meal in menu_data[day]:
                    meal_name = meal.get("name", "")
                    if (chosen_meal_name.lower() in meal_name.lower()
                            or meal_name.lower() in chosen_meal_name.lower()):

                        clicked = False
                        # Method 1: by name+value
                        if meal.get("input_name") and meal.get("input_value"):
                            try:
                                self.page.locator(
                                    f"input[name='{meal['input_name']}'][value='{meal['input_value']}']"
                                ).click(timeout=3000)
                                clicked = True
                            except:
                                pass
                        # Method 2: by ID
                        if not clicked and meal.get("input_id"):
                            try:
                                self.page.locator(f"#{meal['input_id']}").click(timeout=3000)
                                clicked = True
                            except:
                                pass
                        # Method 3: text-based
                        if not clicked:
                            try:
                                short = chosen_meal_name[:25]
                                self.page.locator(
                                    f"text={short}"
                                ).locator("..").locator(
                                    "input[type='radio'], input[type='checkbox']"
                                ).first.click(timeout=3000)
                                clicked = True
                            except:
                                pass

                        if clicked:
                            selected_count += 1
                        break

            if selected_count == 0:
                return False, "Nepodařilo se vybrat žádné jídlo. Struktura stránky se mohla změnit."

            # Submit
            submit_candidates = ["Odeslat", "Uložit", "Potvrdit"]
            submitted = False
            for label in submit_candidates:
                try:
                    self.page.get_by_role("button", name=label).click(timeout=4000)
                    submitted = True
                    break
                except:
                    pass
            if not submitted:
                try:
                    self.page.locator("button[type='submit']").first.click(timeout=4000)
                    submitted = True
                except:
                    pass

            if not submitted:
                return False, f"Vybráno {selected_count} jídel, ale nepodařilo se najít tlačítko Odeslat."

            time.sleep(3)
            return True, f"✅ Objednávka úspěšně odeslána! Vybráno {selected_count} jídel."

        except Exception as e:
            return False, f"Chyba při odesílání: {str(e)[:300]}"

    def close(self):
        try:
            if self.browser:
                self.browser.close()
            if self.playwright:
                self.playwright.stop()
        except:
            pass


# --- AI INTEGRATION ---
def get_ai_choices(api_key, menu_text):
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://strava-automat.streamlit.app",
    }
    prompt = f"""Jsi nutriční poradce. Z dodaného seznamu jídel na celý týden vyber pro každý den právě jedno jídlo, které je nejzdravější a nejchutnější.
Pokud je u dne jen jedno jídlo, vyber ho.

Seznam jídel:
{menu_text}

Odpověz POUZE platným JSON objektem bez markdown, bez vysvětlení:
{{"Pondělí 20.3.": "Přesný název jídla", "Úterý 21.3.": "Přesný název jídla", ...}}
Klíčem musí být přesný název dne ze seznamu výše."""

    data = {
        "model": "google/gemini-2.0-flash-lite-preview-02-05:free",
        "messages": [{"role": "user", "content": prompt}]
    }

    try:
        resp = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers=headers, json=data, timeout=30
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        # Strip markdown code blocks if present
        for marker in ["```json", "```"]:
            if marker in content:
                content = content.split(marker)[1].split("```")[0]
        return json.loads(content.strip())
    except Exception as e:
        st.error(f"Chyba AI: {e}")
        return None


# --- INSTALL PLAYWRIGHT ---
with st.spinner("Inicializuji prostředí..."):
    install_playwright()

# --- UI ---
st.title("🍱 Strava.cz AI Automat")
st.markdown("Inteligentní asistent pro automatické objednávání obědů pomocí AI.")

# Sidebar
with st.sidebar:
    st.image("https://www.strava.cz/strava/web/img/logo.png", width=120)
    st.header("🔑 Přihlašovací údaje")
    zarizeni = st.text_input("Číslo jídelny", placeholder="0000")
    uzivatel = st.text_input("Uživatelské jméno")
    heslo = st.text_input("Heslo", type="password")
    api_key = st.text_input("OpenRouter API Key", type="password",
                             help="Získejte zdarma na openrouter.ai")
    st.info("🔒 Vaše údaje se nikam neukládají.", icon="🔒")
    st.markdown("---")
    st.caption("Powered by Gemini 2.0 Flash + Playwright")

# Session state
for key in ["menu_data", "ai_choices", "bot"]:
    if key not in st.session_state:
        st.session_state[key] = None

col1, col2 = st.columns(2)

# --- STEP 1 ---
with col1:
    if st.button("🔍 1. Načíst menu a nechat AI vybrat", use_container_width=True):
        if not all([zarizeni, uzivatel, heslo, api_key]):
            st.warning("⚠️ Vyplňte všechny údaje v sidebaru.")
        else:
            # Cleanup previous bot
            if st.session_state.bot:
                st.session_state.bot.close()
                st.session_state.bot = None

            with st.status("⚙️ Pracuji...", expanded=True) as status:
                bot = StravaBot(zarizeni, uzivatel, heslo)

                status.write("🌐 Přihlašuji se na Strava.cz...")
                ok, msg = bot.login()

                if not ok:
                    st.error(msg)
                    bot.close()
                    status.update(label="❌ Chyba přihlášení.", state="error")
                else:
                    status.write("📋 Načítám týdenní menu...")
                    menu_data, menu_text = bot.get_weekly_menu()

                    if not menu_data:
                        st.error(menu_text)
                        bot.close()
                        status.update(label="❌ Chyba načítání menu.", state="error")
                    else:
                        st.session_state.menu_data = menu_data
                        st.session_state.bot = bot

                        status.write("🤖 AI vybírá nejlepší jídla...")
                        choices = get_ai_choices(api_key, menu_text)

                        if choices:
                            st.session_state.ai_choices = choices
                            status.update(label="✅ AI vybrala jídla!", state="complete")
                        else:
                            status.update(label="❌ Chyba AI.", state="error")

# Show AI choices
if st.session_state.ai_choices:
    st.markdown("---")
    st.markdown("### 📋 Výběr AI:")
    cols = st.columns(min(len(st.session_state.ai_choices), 5))
    for i, (day, meal) in enumerate(st.session_state.ai_choices.items()):
        with cols[i % len(cols)]:
            st.markdown(f"""
            <div class="status-card">
            <strong>{day}</strong><br/>{meal}
            </div>
            """, unsafe_allow_html=True)
    st.markdown("")

# --- STEP 2 ---
with col2:
    if st.button("✅ 2. Potvrdit a REÁLNĚ OBJEDNAT", use_container_width=True):
        if not st.session_state.ai_choices or not st.session_state.bot:
            st.error("❌ Nejprve spusťte Krok 1.")
        else:
            with st.spinner("📤 Odesílám objednávku na Strava.cz..."):
                ok, msg = st.session_state.bot.place_orders(
                    st.session_state.ai_choices,
                    st.session_state.menu_data
                )
            if ok:
                st.success(msg)
                st.balloons()
            else:
                st.error(msg)

            st.session_state.bot.close()
            st.session_state.bot = None

# Footer
st.divider()
with st.expander("ℹ️ Jak to funguje?"):
    st.markdown("""
    1. **Přihlášení** – Playwright (bezhlavý prohlížeč) se přihlásí na váš účet Strava.cz
    2. **Scraping** – Stáhne texty a prvky všech jídel pro aktuální objednávkové období
    3. **AI výběr** – Google Gemini 2.0 Flash přes OpenRouter vybere nejzdravější jídlo na každý den
    4. **Objednání** – Po vašem potvrzení bot zaklikne vybraná jídla a potvrdí objednávku
    """)
