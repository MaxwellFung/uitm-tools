"""Build a self-contained Windows setup without publishing private SKU mappings."""
from pathlib import Path
import json
import re
import sys

ROOT = Path(__file__).resolve().parent


def render(mapping):
    if (len(mapping) != 3 or len(set(mapping.values())) != 3 or set(mapping) & set(mapping.values())
            or not all(re.fullmatch(r'~[0-9]{8}', code) for code in [*mapping, *mapping.values()])):
        raise ValueError('Expected three distinct pairs of local item codes')
    values = ',\n'.join(f"(N'{src}',N'{dst}')" for src,dst in mapping.items())
    sql = (ROOT/'planning-views.sql').read_text().replace('-- PRIVATE_PAIRS',values)
    script = (ROOT/'Enable-Planning.ps1').read_text()
    return script.replace('\n-- PLANNING_SQL\n','\n'+sql+'\n')


if __name__=='__main__':
    private = Path(sys.argv[1]) if len(sys.argv)>1 else Path.home()/'uitm-tools-local'/'receipt-map.json'
    print(render(json.loads(private.read_text())))
