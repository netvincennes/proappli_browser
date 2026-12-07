"""Quick smoke check for core modules."""
from pathlib import Path
from core.blocker import Blocker, load_list_file
from core.dns_resolver import DohResolver
from core.config import Settings

base = Path(__file__).resolve().parents[1]
bl = load_list_file(base / 'data' / 'blacklist.txt')
blocker = Blocker.from_lists(bl, [])
print('block doubleclick:', blocker.check_url('https://doubleclick.net/x').blocked)
print('allow example:', blocker.check_url('https://example.com').blocked)
s = Settings()
print('doh:', s.doh_endpoint)
# DNS check is network-dependent; do not fail if offline
try:
    r = DohResolver(s.doh_endpoint).resolve('doubleclick.net')
    print('dns source:', r.source, 'blocked:', r.blocked)
except Exception as e:
    print('dns skipped:', e)
