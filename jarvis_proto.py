# jarvis_proto.py  (v3 – cleaned & fixed)

import datetime
import re
import random
import ast
import operator
import sys
import webbrowser

import speech_recognition as sr
import pyttsx3
import wikipedia
import requests
import bs4
from geopy.geocoders import Nominatim

# ── CONFIG ────────────────────────────────────────────────────────────────────
WAKE_WORDS      = ["jarvis", "hey jarvis"]
WEATHER_API_KEY = "YOUR_KEY"        # <-- Put your OpenWeatherMap key here
WOLFRAM_KEY     = None              # optional – set your key to enable
HEADLINES_URL   = "https://www.bbc.com/news"
CITY_NAME       = "New Delhi"       # fallback city if IP geolocation fails
MIC_INDEX       = 2                 # change to your microphone device index
# ─────────────────────────────────────────────────────────────────────────────

# ── TTS engine (offline) ──────────────────────────────────────────────────────
engine = pyttsx3.init()
engine.setProperty("rate", 180)

def speak(text: str):
    print(f"JARVIS: {text}")
    engine.say(text)
    engine.runAndWait()

# ── STT helper ────────────────────────────────────────────────────────────────
recognizer = sr.Recognizer()
microphone = sr.Microphone(device_index=MIC_INDEX)   # single definition

def listen(prompt=None, timeout=None) -> str | None:
    with microphone as source:
        if prompt:
            speak(prompt)
        recognizer.adjust_for_ambient_noise(source, duration=0.5)
        try:
            audio = recognizer.listen(source,
                                      timeout=timeout,
                                      phrase_time_limit=8)
            text = recognizer.recognize_google(audio).lower()
            print(f"You: {text}")
            return text
        except (sr.WaitTimeoutError, sr.UnknownValueError):
            return None

# ── Geo utilities ─────────────────────────────────────────────────────────────
def get_public_ip() -> str | None:
    try:
        return requests.get("https://api.ipify.org", timeout=3).text
    except Exception:
        return None

def city_from_ip() -> str | None:
    ip = get_public_ip()
    if not ip:
        return None
    try:
        geo = requests.get(f"https://ipapi.co/{ip}/json/", timeout=3).json()
        return geo.get("city")
    except Exception:
        return None

def auto_city() -> str:
    return city_from_ip() or CITY_NAME   # CITY_NAME is now always defined

# ── Session memory ────────────────────────────────────────────────────────────
memory = {}   # simple key-value store for the session

def remember(key: str, value: str):
    memory[key] = value
    speak(f"Got it. I'll remember that {key} is {value}.")

def recall(key: str):
    if key in memory:
        speak(f"You told me {key} is {memory[key]}.")
    else:
        speak(f"I don't have anything stored for {key}.")

# ── Skill functions ───────────────────────────────────────────────────────────
def greet():
    hour = datetime.datetime.now().hour
    if 5 <= hour < 12:
        greet_text = "Good morning sir."
    elif 12 <= hour < 17:
        greet_text = "Good afternoon sir."
    else:
        greet_text = "Good evening sir."
    headline = get_headline()
    weather  = get_weather(one_liner=True)
    speak(f"{greet_text} {headline} {weather}")

def get_time():
    now = datetime.datetime.now().strftime("%I:%M %p")
    speak(f"The time is {now}.")

def get_date():
    today = datetime.datetime.now().strftime("%B %d, %Y")
    speak(f"Today is {today}.")

def get_weather(one_liner=False) -> str:
    city = auto_city()
    if WEATHER_API_KEY == "YOUR_KEY":
        msg = "Weather service not configured. Please add your OpenWeatherMap API key."
    else:
        url = (f"https://api.openweathermap.org/data/2.5/weather"
               f"?q={city}&units=metric&appid={WEATHER_API_KEY}")
        try:
            data = requests.get(url, timeout=5).json()
            desc = data["weather"][0]["description"]
            temp = data["main"]["temp"]
            msg  = f"It's {temp:.0f}°C and {desc} in {city}."
        except Exception:
            msg = "Weather unavailable right now."
    if not one_liner:
        speak(msg)
    return msg

def get_headline() -> str:
    """Return one BBC headline, with a safe fallback."""
    try:
        res  = requests.get(HEADLINES_URL, timeout=5,
                            headers={"User-Agent": "Mozilla/5.0"})
        soup = bs4.BeautifulSoup(res.text, "lxml")
        top  = soup.select_one("main h3")
        if top:
            return f"Top story: {top.get_text(strip=True)}."
        # fallback: grab any <h3>
        any_h3 = soup.find("h3")
        return f"Top story: {any_h3.get_text(strip=True)}." if any_h3 else "Headlines unavailable."
    except Exception:
        return "Headlines unavailable."

def wiki_lookup(query: str):
    try:
        result = wikipedia.summary(query, sentences=2)
        speak(result)
    except Exception:
        speak("Sorry, I could not find anything on that topic.")

def open_website(url: str):
    speak("Opening the website.")
    webbrowser.open(url)

def tell_joke():
    jokes = [
        "Why don't scientists trust atoms? Because they make up everything!",
        "I would tell you a UDP joke, but you might not get it.",
        "Why do programmers prefer dark mode? Because light attracts bugs!",
        "There are 10 types of people: those who understand binary and those who don't.",
    ]
    speak(random.choice(jokes))

# ── Safe math evaluator (replaces eval) ──────────────────────────────────────
_SAFE_OPS = {
    ast.Add:  operator.add,
    ast.Sub:  operator.sub,
    ast.Mult: operator.mul,
    ast.Div:  operator.truediv,
    ast.Pow:  operator.pow,
    ast.USub: operator.neg,
}

def _safe_eval_node(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
        return _SAFE_OPS[type(node.op)](_safe_eval_node(node.left),
                                         _safe_eval_node(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
        return _SAFE_OPS[type(node.op)](_safe_eval_node(node.operand))
    raise ValueError(f"Unsafe expression node: {type(node)}")

def safe_calculate(expression: str) -> str:
    try:
        tree   = ast.parse(expression, mode="eval")
        result = _safe_eval_node(tree.body)
        return str(round(result, 6))
    except Exception:
        return None

def calculate(expression: str):
    if WOLFRAM_KEY:
        import wolframalpha
        try:
            client = wolframalpha.Client(WOLFRAM_KEY)
            res    = client.query(expression)
            answer = next(res.results).text
            speak(answer)
            return
        except Exception:
            pass
    # fallback to safe local evaluator
    result = safe_calculate(expression)
    if result:
        speak(f"The answer is {result}.")
    else:
        speak("I could not compute that. Try a simpler expression.")

def what_can_you_do():
    speak(
        "I can tell you the time and date, check the weather, read the latest news, "
        "search Wikipedia, open websites, tell jokes, do basic maths, "
        "and remember things you tell me during our session."
    )

# ── Command router ────────────────────────────────────────────────────────────
def handle_command(command: str) -> bool:
    """Return False to shut down, True to keep listening."""
    cmd = command.lower().strip()

    if any(w in cmd for w in ["time", "clock"]):
        get_time()

    elif "date" in cmd:
        get_date()

    elif "weather" in cmd:
        get_weather()

    elif "headline" in cmd or "news" in cmd:
        speak(get_headline())

    elif "wikipedia" in cmd or "search for" in cmd:
        topic = listen(prompt="What should I look up?", timeout=5)
        if topic:
            wiki_lookup(topic)

    elif "joke" in cmd:
        tell_joke()

    elif "open" in cmd:
        if "youtube" in cmd:
            open_website("https://youtube.com")
        elif "google" in cmd:
            open_website("https://google.com")
        elif "github" in cmd:
            open_website("https://github.com")
        else:
            url = listen(prompt="Which website should I open?", timeout=5)
            if url:
                open_website("https://" + url.replace(" ", ""))

    elif "remember" in cmd:
        # e.g. "remember my name is Alex"
        parts = cmd.replace("remember", "").strip()
        if " is " in parts:
            key, _, value = parts.partition(" is ")
            remember(key.strip(), value.strip())
        else:
            speak("Please say: remember [thing] is [value].")

    elif "recall" in cmd or "what is my" in cmd:
        key = cmd.replace("recall", "").replace("what is my", "").strip()
        recall(key)

    elif "what can you do" in cmd or "help" in cmd:
        what_can_you_do()

    elif "who are you" in cmd:
        speak("I am Jarvis, your personal voice assistant. How can I help you, sir?")

    elif re.search(r'[\d\+\-\*\/\(\)^]', cmd) and "what is" in cmd:
        expression = cmd.replace("what is", "").strip()
        calculate(expression)

    elif any(w in cmd for w in ["exit", "goodbye", "shutdown", "bye"]):
        speak("Shutting down. Goodbye sir.")
        return False

    else:
        speak("I did not understand that command. Say 'help' to hear what I can do.")

    return True

# ── Wake word loop ────────────────────────────────────────────────────────────
def wake_listener():
    while True:
        text = listen(timeout=None)   # wait forever for wake word
        if text and any(w in text for w in WAKE_WORDS):
            speak("Yes sir?")
            command = listen(timeout=10)
            if command:
                if not handle_command(command):
                    break

# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    greet()
    speak("Jarvis is online and listening.")
    wake_listener()
