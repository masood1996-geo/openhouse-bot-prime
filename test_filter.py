"""Quick test to verify the junk filter works correctly."""
import sys, os, re
sys.path.insert(0, os.path.dirname(__file__))
from openhouse.filter import QualityGateFilter

f = QualityGateFilter()

# Junk ads that were slipping through
junk = [
    {'title': 'Möbeltransport Möbeltaxi Umzug Sperrmüll Entrümpel', 'url': 'https://x'},
    {'title': 'Frisch sanierte 2-Zimmer Wohnung', 'url': 'https://x'},    # should PASS
    {'title': '*Einzug ab sofort* Möblierte 2-Zimmer Wohnung', 'url': 'https://x'},  # should PASS
    {'title': 'NEU 8 Fuß Lagercontainer, Seecontainer, Container', 'url': 'https://x'},
    {'title': 'Umzug Transport Sperrmüll Entrümpelung Entsorgung', 'url': 'https://x'},
    {'title': 'Möbeltransport Möbeltaxi Umzug Sperrmüll Entrümpel', 'url': 'https://x'},
    {'title': 'Garage zu vermieten in Mitte', 'url': 'https://x'},
    {'title': 'Stellplatz zu vermieten', 'url': 'https://x'},
    {'title': '1-Zimmer-Wohnung zu vermieten Wedding', 'url': 'https://x'},  # should PASS
    {'title': 'Bürofläche 50m² in Kreuzberg', 'url': 'https://x'},
    {'title': 'Reinigungsservice Berlin', 'url': 'https://x'},
]

print("Filter test results:")
print("-" * 60)
for expose in junk:
    result = f.is_interesting(expose)
    status = "PASS" if result else "BLOCKED"
    print(f"  [{status}]: {expose['title'][:55]}")
