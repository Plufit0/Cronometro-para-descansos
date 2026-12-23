"""Qué logo y qué canciones entran en el .exe.

Lo usa Cronometro.spec para armarlo y build.bat para contar, al final, qué quedó
adentro y avisar si falta algo. Los textos van sin tildes: salen en la consola.
"""
import re
from pathlib import Path

EMBED = re.compile(
    r"^(branding(_\d{1,3})?\.(jpg|jpeg|png)|Cancion_[12]\.wav)$", re.IGNORECASE)
SIMILAR = re.compile(r"^(branding|canci[oó]n)", re.IGNORECASE)
SONGS = ("Cancion_1.wav", "Cancion_2.wav")


def _files(folder: Path) -> list:
    return sorted((f for f in folder.iterdir() if f.is_file()),
                  key=lambda f: f.name.lower())      # mismo orden en todo sistema


def included(folder: Path) -> list:
    """Los archivos que van adentro del .exe."""
    return [f for f in _files(folder) if EMBED.match(f.name)]


def _opacity(name: str) -> int:
    number = re.search(r"_(\d+)\.", name)
    return min(100, int(number.group(1))) if number else 35


def _is_wav(path: Path) -> bool:
    with path.open("rb") as f:
        head = f.read(12)
    return head[:4] == b"RIFF" and head[8:] == b"WAVE"


def _advice(name: str) -> str:
    """Cómo llamar a un archivo que se parece a uno que entra."""
    parts = name.split(".")
    fixed = f"{parts[0]}.{parts[-1]}"       # branding_60.jpg.png → branding_60.png
    if EMBED.match(fixed):
        return f'renombralo a "{fixed}"'
    if name.lower().startswith("branding"):
        return "tiene que llamarse como branding_60.jpg (o .jpeg, o .png)"
    return "tiene que ser un .wav y llamarse Cancion_1.wav o Cancion_2.wav"


def report(folder: Path) -> list:
    """Renglones para mostrar: lo incluido y los avisos."""
    files = included(folder)
    songs = [f for f in files if f.suffix.lower() == ".wav"]
    # branding_00 es el ejemplo vacio: entra, pero no se ve
    logos = [f for f in files if f not in songs and _opacity(f.name) > 0]
    lines = ["Adentro del .exe quedo:"]
    lines += [f"  - Cancion: {f.name}" for f in songs]
    lines += [f"  - Logo: {f.name} (se ve al {_opacity(f.name)}%)" for f in logos[:1]]
    if not songs and not logos:
        lines.append("  - Solo el programa, sin logo ni canciones")

    warnings = []
    present = {f.name.lower() for f in songs}
    warnings += [f"falta {name}" for name in SONGS if name.lower() not in present]
    if not songs:
        warnings.append("sin canciones, el final no va a tener musica")
    if not logos:
        warnings.append("sin logo propio, el reloj sale limpio (si no querias "
                        "ponerle uno, esta bien)")
    warnings += [f'"{f.name}" no es un WAV de verdad: esa cancion no va a sonar. '
                 "Hay que convertirla, no alcanza con cambiarle el nombre"
                 for f in songs if not _is_wav(f)]
    if len(logos) > 1:
        warnings.append(f'hay mas de un logo y se usa solo "{logos[0].name}"')
    warnings += [f'"{f.name}" no entra: {_advice(f.name)}'
                 for f in _files(folder)
                 if SIMILAR.match(f.name) and not EMBED.match(f.name)]
    return lines + [f"  AVISO: {w}" for w in warnings]


if __name__ == "__main__":
    print("\n".join(report(Path(__file__).resolve().parent)))
