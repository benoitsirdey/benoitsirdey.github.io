"""
Automated financial morning brief - version 1 (Benoit SIRDEY).

Published, sanitized copy. Credentials have been removed from the code and are
read from environment variables:
    LLM_API_KEY         API key of the language-model provider
    LLM_MODEL           model name
    LLM_BASE_URL        optional: endpoint of any OpenAI-compatible provider
    SMTP_USER           sending Gmail address
    SMTP_APP_PASSWORD   Gmail app password
    BRIEF_RECIPIENT     recipient address

Note: the headline extraction parses the HTML of finance.yahoo.com. Yahoo
Finance offers no official API for this use and its page structure changes,
so this extraction probably no longer works as is.
"""
import datetime
import os
import time
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import pytz
from bs4 import BeautifulSoup
from openai import OpenAI
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

HOUR_OF_EXECUTION = 15
MIN_OF_EXECUTION = 30
REQUEST_TIMEOUT = 15
TIME_SLEEP = 60

LLM_API_KEY = os.environ["LLM_API_KEY"]
LLM_MODEL = os.environ["LLM_MODEL"]
LLM_BASE_URL = os.environ.get("LLM_BASE_URL")  # None = provider default
SMTP_USER = os.environ["SMTP_USER"]
SMTP_APP_PASSWORD = os.environ["SMTP_APP_PASSWORD"]
RECIPIENT_EMAIL = os.environ["BRIEF_RECIPIENT"]

while True:

    # --- 1. Wait for the scheduled time (Paris time) ---
    paris_tz = pytz.timezone("Europe/Paris")
    while True:
        now = datetime.datetime.now(paris_tz)
        if now.hour == HOUR_OF_EXECUTION and now.minute == MIN_OF_EXECUTION:
            print("Scheduled time reached - starting process...")
            break
        time.sleep(TIME_SLEEP)

    # --- 2. Load the Yahoo Finance home page in headless Firefox ---
    options = Options()
    options.add_argument("--headless")
    driver = webdriver.Firefox(options=options)

    while True:
        try:
            driver.get("https://finance.yahoo.com/")
            WebDriverWait(driver, REQUEST_TIMEOUT).until(
                EC.presence_of_all_elements_located((By.TAG_NAME, "h3"))
            )
            break
        except Exception:
            print("Timed out waiting for the news section to load")
            time.sleep(TIME_SLEEP)

    html = driver.page_source
    driver.quit()

    # --- 3. Extract headlines and links (depends on the page's HTML structure) ---
    soup = BeautifulSoup(html, "html.parser")
    articles = []
    for tag in soup.select("h3"):
        title = tag.get_text(strip=True)
        a_tag = tag.find_parent("a")
        if a_tag and a_tag.get("href"):
            link = a_tag["href"]
            if not link.startswith("http"):
                link = "https://finance.yahoo.com" + link
            articles.append((title, link))
    print("Articles are ready")

    # --- 4. Ask the model for a structured brief ---
    client = OpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)

    prompt = f"""
    Today is {datetime.date.today()}.
    By looking at each of the links sent and by considering that you are an experienced financial analyst specializing in summarizing stock market and economic news.
    Based on provided articles (from Yahoo Finance), analyze and select only the most relevant information for an investor, excluding secondary or repetitive details.
    Organize the summary into a maximum of 10 clear and well-structured paragraphs, with a total maximum length of 1,000 words, in french.
    Each paragraph may combine and cross-reference information from multiple articles if they relate to the same topic or trend.
    Highlight economic trends, stock market developments, significant corporate movements, political or regulatory decisions affecting markets, and any elements that could influence an investment strategy.
    Conclude with a clear and precise investment recommendation section, supported by arguments based on the summarized information.
    The tone must remain objective, factual, and professional, avoiding any excessive or unjustified speculation.
    Finally, if you don't receive a link to watch, return that you received nothing.
    Articles are here :
    """
    for article in articles:
        prompt += f" {article[0]} : {article[1]} \n"

    response = client.chat.completions.create(
        model=LLM_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
    )
    summary = response.choices[0].message.content
    print("Summary is ready")

    # --- 5. Send the brief by e-mail ---
    msg = MIMEMultipart()
    msg["From"] = SMTP_USER
    msg["To"] = RECIPIENT_EMAIL
    msg["Subject"] = f"Daily Finance News Summary - {datetime.date.today()}"
    msg.attach(MIMEText(summary, "plain", "utf-8"))

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(SMTP_USER, SMTP_APP_PASSWORD)
            server.sendmail(SMTP_USER, RECIPIENT_EMAIL, msg.as_string())
        print("Email sent successfully")
    except Exception as e:
        print(f"Failed to send email: {e}")

    time.sleep(TIME_SLEEP)
