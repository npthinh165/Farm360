"""30 concurrent authenticated GETs: a small-data local smoke test, not capacity certification."""
import concurrent.futures
import http.cookiejar
import json
import os
import re
import statistics
import time
import urllib.parse
import urllib.request
from pathlib import Path

url = os.getenv('FARM360_URL', 'http://127.0.0.1:8000')
cookies = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))
html = opener.open(url + '/accounts/login/').read().decode()
csrf = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', html).group(1)
payload = urllib.parse.urlencode({'username': 'owner', 'password': os.environ['FARM360_DEMO_PASSWORD'], 'csrfmiddlewaretoken': csrf}).encode()
with opener.open(urllib.request.Request(url + '/accounts/login/', data=payload, headers={'Referer': url + '/accounts/login/'})) as response:
    assert response.url == url + '/', 'Login failed'
cookie = '; '.join(f'{item.name}={item.value}' for item in cookies)

def request_page(index):
    route = ['/', '/batches/', '/inventory/', '/reports/'][index % 4]
    started = time.perf_counter()
    with urllib.request.urlopen(urllib.request.Request(url + route, headers={'Cookie': cookie}), timeout=40) as response:
        response.read()
        return {'route': route, 'status': response.status, 'seconds': round(time.perf_counter() - started, 4)}

with concurrent.futures.ThreadPoolExecutor(max_workers=30) as pool:
    samples = list(pool.map(request_page, range(120)))
times = sorted(sample['seconds'] for sample in samples)
result = {'concurrent_workers': 30, 'requests': len(samples), 'all_200': all(s['status'] == 200 for s in samples),
    'p95_seconds': times[int(len(times) * .95) - 1], 'max_seconds': max(times), 'mean_seconds': round(statistics.mean(times), 4),
    'scope': 'Local SQLite, demo dataset, authenticated GET only, development server; not write/load/SLA certification.', 'samples': samples}
(Path(__file__).resolve().parent.parent / 'docs' / 'load-results.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps({k: v for k, v in result.items() if k != 'samples'}))
