import requests
from bs4 import BeautifulSoup


def _extract_date_and_source(text):
    parts = text.split('|||')
    if len(parts) >= 2:
        date = parts[0].strip()
        source_part = parts[1]
        if 'Source:' in source_part:
            source = source_part.split('Source:')[-1].strip('|').strip()
        else:
            source = None
    elif 'Source:' in text:
        parts = text.split('Source:')
        date   = parts[0].strip().replace('|', '').strip()
        source = parts[1].strip().replace('|', '').strip()
    else:
        date, source = None, None
    return date, source


def scrape_articles(url) -> list[dict]:
    headers  = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    response = requests.get(url, headers=headers, timeout=30)
    response.raise_for_status()

    soup       = BeautifulSoup(response.content, 'html.parser')
    containers = soup.find_all('div', class_='newsLink')
    articles   = []

    for container in containers:
        try:
            link_elem = container.find('a', href=lambda x: x and '/news-release/' in x)
            if not link_elem:
                continue

            title = link_elem.get_text(strip=True)
            href  = link_elem.get('href', '')
            if href and not href.startswith('http'):
                href = f"https://www.globenewswire.com{href}"

            date_elem = container.find(class_=lambda x: x and 'date' in str(x).lower())
            raw_text  = (date_elem or container).get_text(separator='|', strip=True)
            date, source = _extract_date_and_source(raw_text)

            articles.append({
                "title":          title,
                "published_date": date   or "Date not found",
                "source":         source or "Source not found",
                "link":           href,
            })
        except Exception:
            continue

    return articles
