"""One-time reversible cleanup for the shop service. Defaults to preview."""
import argparse, asyncio, json, os, re, subprocess, sys
from pathlib import Path
from urllib.parse import urlsplit

SHOE_MODELS = (
    (r"\bshox[\s-]*tl\b", "Nike Shox TL"),
    (r"\bshox[\s-]*r4\b", "Nike Shox R4"),
    (r"\bshox[\s-]*nz\b", "Nike Shox NZ"),
    (r"\b(?:air[\s-]*force(?:[\s-]*(?:1|one)(?!\d))?|af[\s-]?1(?!\d))", "Nike Air Force 1"),
    (r"\b(?:air[\s-]*jordan|jordan|aj)[\s-]*(\d{1,2})(?![\d.])", "Air Jordan {}"),
    (r"\bsb[\s-]*dunk|\bdunk\b.*\bsb\b", "Nike SB Dunk"),
    (r"\bdunks?\b", "Nike Dunk"),
    (r"\bair[\s-]*max[\s-]*(plus|tn|dn8|dn|\d{1,4})\b", "Nike Air Max {}"),
    (r"\b(?:new[\s-]*balance|nb)\b.*?(?<![A-Za-z0-9-])[A-Z]{0,2}(2002R?|1906[RADL]?|9060|1000|860|99[0-3](?:v\d)?|327|530|550|574|480|740|610|1080|204L)(?!\d)", "New Balance {}"),
    (r"\byeezy\b.*?(?<![A-Za-z0-9-])(350|380|450|500|700|750|slide|foam)(?!\d)", "Adidas Yeezy {}"),
    (r"\b(samba|gazelle|campus|spezial|superstar)\b", "Adidas {}"),
    (r"\bgel[\s-]*(kayano[\s-]*14|1130|1090|nyc)\b", "Asics Gel-{}"),
    (r"\b(blazer|cortez|vomero|p-?6000)\b", "Nike {}"),
    (r"\b(kobe|lebron)[\s-]*(\d{1,2})?\b", "Nike {}"),
    (r"\b(?:balenciaga|blcg)\b.*\b(track|triple[\s-]*s|3xl|10xl|cargo)\b", "Balenciaga {}"),
    (r"\b(xt-?6|xt-?4|speedcross|xt-quest)\b", "Salomon {}"),
    (r"\b(speedcat)\b", "Puma {}"),
    (r"\b(old[\s-]*skool|sk8)\b", "Vans {}"),
    (r"\b(chuck[\s-]*70)\b", "Converse {}"),
    (r"\b(ultra[\s-]*boost)\b", "Adidas {}"),
)


ON_MODEL = re.compile(
    r"(?<![a-z0-9])(?:on[\s-]*(?:running[\s-]*)?|昂跑\s*)?cloud[\s-]*"
    r"(?P<line>monster|surfer|runner|swift|venture|stratus|horizon|vista|flow|flyer|"
    r"boom|ultra|nova|tilt|rock|away|pulse|go|ace|spark|rift|roam|wander|sky|x)?"
    r"[\s-]*(?P<version>[1-9](?:\.[0-9])?)?(?![a-z0-9])", re.I)

exclude = re.compile(r'\b(?:boots?|slippers?|slides?|sandals?|foam|loafers?|clogs?|mules?|heels?|ugg|crocs|cloudrock|ботин\w*|сапог\w*|шл[её]п\w*|туфл\w*|сандал\w*|тапк\w*|лофер\w*|угги)\b', re.I)
positive = re.compile(r'\b(?:sneakers?|trainers?|running shoes?|кросс(?:ов\w*|ы)|кед[ыа]?|air presto|air zoom|kayano|gel[- ]?nyc|gel[- ]?1130|zoomx|pegasus|metaspeed|990v[1-6])\b|运动鞋|跑鞋|篮球鞋', re.I)
models = [re.compile(p, re.I) for p,_ in SHOE_MODELS]

def key(url):
    u = urlsplit(url.strip())
    if not u.hostname or u.scheme not in ('http','https','') or not u.path.strip('/'):
        raise ValueError
    path = u.path
    if u.hostname == 'photo.yupoo.com':
        path = re.sub(r'/(?:small|square|big|thumb|medium|large|original|tiny)\.\w+$','/',path,flags=re.I)
    return u.hostname, path

def classify(row):
    if row['category'] != 'Обувь':
        return 'other'
    try:
        groups = json.loads(row['color_photos'] or '{}')
        if not isinstance(groups,dict) or any(not isinstance(g,list) for g in groups.values()):
            return 'invalid'
        photos = {key(x) for group in groups.values() for x in group if x}
        if row['photo_url']:
            photos.add(key(row['photo_url']))
        if row['photo_id']:
            return 'review'
    except (TypeError,ValueError,AttributeError):
        return 'invalid'
    if len(photos) != 5:
        return 'other'
    name = ' '.join(row[k] or '' for k in ('title','name','hint'))
    if exclude.search(name):
        return 'other'
    on = ON_MODEL.search(name)
    if positive.search(name) or (on and any(on.groups())) or any(p.search(name) for p in models):
        return 'match'
    return 'review'

async def clean(con, mode):
    async with con.transaction(isolation='repeatable_read'):
        if mode == 'restore':
            print(await con.execute("""UPDATE products SET active=1 WHERE active=0 AND id IN
                (SELECT pid FROM shop_five_sneakers_20270102)"""))
            await con.execute("DROP TABLE shop_five_sneakers_20270102")
            return
        ids, review = [], 0
        async for row in con.cursor("""SELECT id,name,category,photo_url,photo_id,color_photos,
            to_jsonb(p)->>'title' AS title,to_jsonb(p)->>'supplier_hint' AS hint
            FROM products p WHERE active=1 AND category='Обувь' ORDER BY id""",prefetch=300):
            status = classify(row)
            if status == 'match':
                if len(ids)<5:
                    print(row['id'], str(row['name'])[:75])
                ids.append(row['id'])
            elif status in ('review','invalid'):
                review += 1
        print('Кроссовки с 5 фото:',len(ids),'Пропущено неоднозначных записей:',review)
        if mode != 'apply' or not ids:
            return
        await con.execute("CREATE TABLE shop_five_sneakers_20270102(pid bigint PRIMARY KEY)")
        count = await con.fetchval("""WITH changed AS (
            UPDATE products SET active=0 WHERE active=1 AND id=ANY($1::bigint[]) RETURNING id
            ), saved AS (INSERT INTO shop_five_sneakers_20270102 SELECT id FROM changed RETURNING pid)
            SELECT count(*) FROM saved""", ids)
        if count != len(ids):
            raise RuntimeError("Каталог изменился, операция отменена")

async def run(mode):
    import asyncpg
    con = await asyncpg.connect(os.environ['DATABASE_URL'].strip().strip("\"'"),statement_cache_size=0)
    try:
        await clean(con,mode)
        print('Готово')
    finally:
        await con.close()

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode',choices=['preview','apply','restore'],default='preview',nargs='?')
    mode = parser.parse_args().mode
    if os.environ.get('SHOP_FIVE_CHILD') != '1':
        pid = int(subprocess.check_output(['systemctl','show','-p','MainPID','--value','shop']))
        proc = Path('/proc')/str(pid)
        if not pid or not (proc/'cwd').samefile(Path.cwd()):
            sys.exit('Запусти из рабочей папки сервиса shop')
        python = os.fsdecode((proc/'cmdline').read_bytes().split(b'\0')[0])
        if not Path(python).is_absolute() or not Path(python).name.startswith('python'):
            sys.exit('Не найден Python сервиса shop')
        dsn = next((x.split(b'=',1)[1] for x in (proc/'environ').read_bytes().split(b'\0') if x.startswith(b'DATABASE_URL=')),None)
        if not dsn:
            sys.exit('DATABASE_URL не найден у shop')
        os.execve(python,[python,'-I',str(Path(__file__).resolve()),mode],dict(os.environ,DATABASE_URL=os.fsdecode(dsn),SHOP_FIVE_CHILD='1'))
    asyncio.run(run(mode))
