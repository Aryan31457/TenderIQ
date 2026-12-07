import sqlite3

conn = sqlite3.connect(r'C:\Users\user\Desktop\Work\Automation\Master_Scraper\consint_tenders.db')
c = conn.cursor()
keywords = ['software', 'hospital', 'medical', 'digitiz', 'empanel', 'consultan', 'portal', 'cloud', 'data', 'network', 'analytics', 'health', 'system']
for kw in keywords:
    c.execute("SELECT count(*) FROM tenders WHERE title LIKE ? OR organisation_chain LIKE ?", (f'%{kw}%', f'%{kw}%'))
    print(f'Term "{kw}": {c.fetchone()[0]} tenders')

c.execute("SELECT id, portal_name, tender_id, title FROM tenders WHERE title LIKE '%hospital%' OR title LIKE '%software%' OR title LIKE '%data%' OR title LIKE '%empanel%' OR title LIKE '%health%' LIMIT 20")
rows = c.fetchall()
print(f"\nSample interesting tenders ({len(rows)}):")
for r in rows:
    print(f"[{r[1]}] {r[2]} | {r[3][:80]}")
