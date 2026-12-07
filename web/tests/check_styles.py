"""Screens may not set their own padding, height, font or font size inline (Stephen's consistency rule, Dec 7 2026):
sizes come from the shared classes in styles.css, so the same role looks the same everywhere.

    python tests/check_styles.py

Allowed: values worked out at run time (a variable, not a number), sizes of pictures and canvases (width/height of
100%), and the full-screen designer and design previews, which draw at the design's own size."""
import re, sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / 'src'
EXEMPT = {'Designer.tsx', 'ThumbnailBuilder.tsx', 'PostPicture.tsx', 'PostPreview.tsx', 'WorkspaceCover.tsx', 'LogoPicker.tsx', 'CoverPicker.tsx'}
STYLE = re.compile(r'style=\{\{(.*?)\}\}', re.S)
BANNED = re.compile(r"\b(padding\w*|minHeight|maxHeight|height|fontSize|font|lineHeight)\s*:\s*([^,}]+)")


def literal(v: str) -> bool:
    v = v.strip()
    return bool(re.fullmatch(r"-?[\d.]+|'[^']*'|\"[^\"]*\"", v)) and v.strip("'\"") not in ('100%', 'auto', '0', 'none')


bad = []
for f in sorted([*SRC.glob('*.tsx'), *(SRC / 'screens').glob('*.tsx')]):
    if f.name in EXEMPT:
        continue
    text = f.read_text()
    for m in STYLE.finditer(text):
        for prop, val in BANNED.findall(m.group(1)):
            if literal(val):
                line = text[:m.start()].count('\n') + 1
                bad.append(f'{f.relative_to(SRC.parent)}:{line}: inline {prop}: {val.strip()}')
if bad:
    print(f'{len(bad)} inline sizes (use a shared class instead):')
    print('\n'.join(' - ' + b for b in bad))
    sys.exit(1)
print('ok')
