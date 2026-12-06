# Modo español (`--lang es`)

Fork de [Jakeschincariol/instagram-agent-skill](https://github.com/Jakeschincariol/instagram-agent-skill) con un modo en español. El inglés sigue siendo el modo por defecto y da los mismos resultados que el original. Lo comprobé con `diff` sobre la salida JSON de los seis scripts.

## Qué cambió

Los seis scripts aceptan `--lang es`. Sin esa opción, funcionan igual que el original.

| script | qué cambia en español |
| --- | --- |
| `ig-reel/hookscore.py` | listas de tensión, aperturas débiles, imperativos y números hablados; regex Unicode; comparación sin tildes ("perdi" = "perdí"); ventana de largo propia; `--wps` |
| `ig-human/detect.py` | regex Unicode; pronombres en español; en vez de contracciones cuenta marcas del habla ("pa'", "o sea", "la verdad", "¿no?"); usa `slop.es.json` |
| `ig-human/humanize.py` | usa `slop.es.json`; limpia el "¡!" que queda cuando se borra una frase entre signos |
| `ig-caption/caption.py` | hashtags con tilde, llamados a la acción en español, hashtags de relleno en español |
| `ig-reel/beats.py` | regex Unicode y palabras vacías en español (`--wpm` ya existía) |
| `ig-viral/swipe.py` | clasifica con `hooks.es.json` y puntúa con `hookscore` en español |

Archivos nuevos:

- `skills/ig-reel/hooks.es.json`: las 26 fórmulas, con los mismos ids y el mismo orden. Los ejemplos son de domótica, seguridad y redes en Panamá. Las regex `match` están escritas para el español, no traducidas. Cada ejemplo se clasifica en su propia fórmula (26/26; el original en inglés da 20/26).
- `skills/ig-human/slop.es.json`: 73 palabras, 44 frases y 17 estructuras típicas de texto generado en español. Los caracteres invisibles y la tipografía son los mismos del original.
- `tools/auc.py`: la prueba de validación (ver abajo).

## Valores provisionales

Estos números son un punto de partida. No están validados todavía:

| valor | inglés (original) | español (provisional) |
| --- | --- | --- |
| palabras ideales del gancho | 5-12 | 6-14 |
| caracteres en pantalla | 60 | 72 |
| palabras por segundo | 2.75 | 2.75, cámbialo con `--wps` |
| marcas del habla por 100 palabras para puntaje humano | 3.0 contracciones | 2.0 |

El español usa entre 15 y 25 % más palabras que el inglés para decir lo mismo. Por eso la ventana es más ancha.

## Medir tu velocidad

Toma 3 reels tuyos. Cuenta las palabras del gancho y divídelas entre los segundos que tardas en decirlas. Saca el promedio y pásalo así:

```bash
python3 skills/ig-reel/hookscore.py hooks.txt --lang es --wps 2.4
python3 skills/ig-reel/beats.py guion.txt --lang es --wpm 144   # wpm = wps x 60
```

Vale lo mismo para el inglés: si hablas más lento que un nativo, usa `--wps` también en inglés.

## Validar el español

Es la misma prueba que hizo el autor en inglés (AUC 0.83 entre ganchos reales y malos):

1. Junta unos 80 ganchos de reels o shorts hispanos de tu nicho: los 8 mejores y los 8 peores de cada canal. Para shorts, `yt-dlp` con `--sub-langs "es.*"`.
2. Escribe unos 10 ganchos malos a propósito: saludos, preámbulos, frases vacías.
3. Arma un TSV con `label` (1 real, 0 malo) y `hook`.
4. Corre `python3 tools/auc.py corpus_es.tsv --lang es`.
5. Si sale menos de 0.80, ajusta las listas de `ES` en `hookscore.py` y vuelve a correrlo.

Después de 20 a 30 posts propios, repite la prueba poniendo 1 en tus mejores reels y 0 en los peores. Con tus datos, el puntaje deja de medir ganchos en general y empieza a medir los que funcionan con tu público.

## Problemas del original que no toqué

Los dejé como están en inglés para no cambiar sus resultados. En español ya van corregidos:

- `hookscore.py` detecta aperturas débiles con `startswith` sin límite de palabra, así que "so" también marca "software...".
- `PROPER_RE.match()` nunca encuentra un nombre propio en un token suelto por el `(?<!^)`, así que en FRONTLOAD los nombres nunca cuentan como dato.

## Traer cambios del original

```bash
git fetch upstream
git merge upstream/main
```

Los cambios en inglés casi no deberían chocar con los míos, porque el modo español vive en bloques aparte.
