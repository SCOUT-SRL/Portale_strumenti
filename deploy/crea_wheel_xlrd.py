"""Ricostruisce xlrd-2.0.2-py2.py3-none-any.whl dai file installati (pacchetto solo Python; PyPI non raggiungibile).

    python deploy\\crea_wheel_xlrd.py deploy\\wheels

Serve un Python con xlrd 2.0.2 installato (PC di sviluppo). deploy/wheels non va nel repository."""
import base64, hashlib, os, sys, zipfile
import xlrd

dest = sys.argv[1]
sp = os.path.dirname(os.path.dirname(xlrd.__file__))
dist = 'xlrd-2.0.2.dist-info'
file = []
for radice in ('xlrd', dist):
    for d, dirs, fs in os.walk(os.path.join(sp, radice)):
        dirs[:] = [x for x in dirs if x != '__pycache__']
        for f in fs:
            if f in ('RECORD', 'INSTALLER', 'REQUESTED', 'direct_url.json') or f.endswith('.pyc'):
                continue
            full = os.path.join(d, f)
            file.append((os.path.relpath(full, sp).replace(os.sep, '/'), open(full, 'rb').read()))
nome = os.path.join(dest, 'xlrd-2.0.2-py2.py3-none-any.whl')
record = []
with zipfile.ZipFile(nome, 'w', zipfile.ZIP_DEFLATED) as z:
    for arc, dati in sorted(file):
        z.writestr(arc, dati)
        h = base64.urlsafe_b64encode(hashlib.sha256(dati).digest()).rstrip(b'=').decode()
        record.append(f'{arc},sha256={h},{len(dati)}')
    record.append(f'{dist}/RECORD,,')
    z.writestr(f'{dist}/RECORD', '\n'.join(record) + '\n')
print(nome, len(file), 'file')
