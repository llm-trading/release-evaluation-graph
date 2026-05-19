import requests
from bs4 import BeautifulSoup


def fetch_article(url: str) -> dict:
    headers  = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    response = requests.get(url, headers=headers, timeout=30)
    response.raise_for_status()

    soup = BeautifulSoup(response.content, 'html.parser')

    headline_tag = soup.find('h1', class_='article-headline')
    title = headline_tag.get_text(strip=True) if headline_tag else None

    meta_tag = soup.find('p', class_='article-published-source')
    published_date, source = None, None
    if meta_tag:
        time_tag = meta_tag.find('time')
        published_date = time_tag.get_text(strip=True) if time_tag else None
        source_span = meta_tag.find('span', class_='article-source')
        if source_span:
            name_tag = source_span.find('a', itemprop='name')
            source   = name_tag.get_text(strip=True) if name_tag else None

    body_div   = soup.find('div', class_='article-body')
    paragraphs = []
    if body_div:
        for p in body_div.find_all('p'):
            text = p.get_text(separator=' ', strip=True)
            if text:
                paragraphs.append(text)

    return {
        "title":          title          or "Title not found",
        "published_date": published_date or "Date not found",
        "source":         source         or "Source not found",
        "link":           url,
        "body":           "\n\n".join(paragraphs),
    }
