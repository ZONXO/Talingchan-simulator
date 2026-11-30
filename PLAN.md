# Project Plan — Battle of Talingchan (BOT TCG) Database, Meta Archive & Match Simulator

> เป้าหมาย: สร้างฐานข้อมูลการ์ดของ Battle of Talingchan ที่เก็บเองได้, ระบบจัดเด็คและเก็บประวัติเด็คจาก Tournament (พร้อมตรวจกฎ & การ์ดบาปอัตโนมัติ) และต่อยอดสู่ระบบจำลองการเล่นและการแข่งขัน (Monte Carlo → Manual Playtest → Rules Engine + AI Bot)

---

## โครงสร้างฐานความรู้ที่มีแล้ว (Source of Truth)

| ไฟล์ | บทบาท |
| :--- | :--- |
| `AGENTS.md` | กฎกลางสำหรับ AI และ Swarm Worker ทุกตัว |
| `docs/rules/rulebook_v3.2.md` | กฎการเล่น Ver. 3.2 (Zones, Phases, GEM, 17 Keywords, Effect Layers 0–4) |
| `docs/rules/tournament_rules.md` | กฎแข่งขัน Floor Rules (Deck Rules, Side Deck BO3, Match Format, Sudden Death) |
| `data/banlists/schema.json` | โครงสร้างมาตรฐานไฟล์การ์ดบาป (0, 1, 2 ใบ, เลือกใส่, เงื่อนไขพิเศษทั้งเด็ค) |
| `data/banlists/2569-12.template.json` | เทมเพลตการ์ดบาป ธ.ค. 69 (รอแมป `card_id` จริงหลังจบ Phase 1) |

---

## แผนพัฒนา 4 เฟส (Modular Roadmap)

ออกแบบให้แต่ละ Phase แยกโมดูลชัดเจน สามารถทำทีละขั้น หรือแบ่งงานผ่าน `/swarm` ได้ง่าย

### Phase 1: Card Database & Ingestion Pipeline
**เป้าหมาย:** มีฐานข้อมูล SQLite ของการ์ดทั้งหมดจาก `bottcg.com/cards` พร้อมข้อมูลที่มีโครงสร้างและแมปการ์ดบาป ธ.ค. 69 ครบ 100%

* **1.1 สำรวจและดึงข้อมูลการ์ด (`scraper/`):**
  * ตรวจสอบโครงสร้างข้อมูล/API ของ `https://bottcg.com/cards` (ใช้ Rate limit ที่สุภาพและเก็บ cache ดิบไว้ใน `data/raw/` เพื่อไม่ยิงซ้ำ)
  * ดึงฟิลด์สำคัญ: `card_id` (รหัสชุด เช่น `SD01-001`), `name`, `card_type` (`Avatar` / `Magic` / `Construct` / `LIFE` / `Token`), `magic_subtype` (`Normal` / `Modification` / `React` / `Land`), `color`, `cost`, `gem_value`, `gem_color`, `power`, `symbol`, `is_only_one`, `is_biased` (ลำเอียง), `is_collab` (โดนใจ), `raw_text`, `rule_text_hash` (`#` rule), `set_code`, `image_url`
* **1.2 ออกแบบ SQLite Schema (`db/schema.sql`):**
  * ตาราง `cards`, `card_aliases` (รองรับกฎ `#นับว่าเป็น "..."` และ `#นับเป็นชื่อ ...`), `card_keywords` (แท็ก 17 คีย์เวิร์ดอัตโนมัติจาก `raw_text`)
* **1.3 ยืนยัน Banlist ธ.ค. 69 (`data/banlists/2569-12.json`):**
  * นำชื่อและ `card_id` จากฐานข้อมูลจริงมาแมปใส่แทน `TODO` ใน `2569-12.template.json` ให้ครบทุกใบและบันทึกเป็น `2569-12.json` (`status: "verified"`)
* **Definition of Done:** Query การ์ดได้ทุกใบใน SQLite, แยกประเภท/สี/Cost/GEM/Symbol/Only#1 ได้ถูกต้อง และไฟล์ `2569-12.json` ผ่าน JSON Schema Validation

---

### Phase 2: Deck Validator, Deck Builder & Tournament Archive
**เป้าหมาย:** เก็บเด็คของเราและประวัติเด็คจากงาน Tournament ย้อนหลัง พร้อมตรวจสอบความถูกต้องตามกฎและวิเคราะห์ Meta ได้

* **2.1 Database Tables สำหรับ Deck & Tournament:**
  * `decks` (`id`, `name`, `archetype`, `format` BO1/BO3, `banlist_version`, `created_at`)
  * `deck_cards` (`deck_id`, `card_id`, `zone`: `main` / `life` / `side`, `quantity`)
  * `tournaments` (`id`, `name`, `date`, `tier`: 1/2/3, `format`, `banlist_version`, `player_count`)
  * `tournament_entries` (`tournament_id`, `deck_id`, `player_name`, `placement`, `wins`, `losses`)
  * `matches` (`tournament_id`, `entry_a_id`, `entry_b_id`, `winner_entry_id`, `round_number`)
* **2.2 Deck & Banlist Validator (`engine/validator.py`):**
  * ตรวจ Main Deck = 50 ใบ, LIFE = 5 ใบชื่อไม่ซ้ำ, Only#1 = 1 ใบ (รองรับข้อยกเว้น 50 ใบ และ Only#1 มากกว่า 1 ใบ)
  * ตรวจโควตาซ้ำไม่เกิน 4 ใบ (รวม Main + Side และรองรับกฎชื่อเสริม 8 ใบ / ชื่อหลักร่วม 4 ใบ)
  * ตรวจ Side Deck BO3 (สูงสุด 10 + 1 Only#1, ห้าม LIFE Card) และ BO1 (ห้ามมี Side Deck)
  * ตรวจการ์ด "ลำเอียง" และตรวจ Banlist ตามเวอร์ชันที่เลือกครบทั้ง 4 ประเภท (`banned`, `limited_1`, `limited_2`, `choice_groups`, `deck_constraints`)
  * เขียน Unit Test ครอบคลุมทุก Edge Case ใน Rulebook + Floor Rules
* **2.3 Import/Export & Meta Analytics:**
  * รองรับการนำเข้า Deck List จากรูปแบบ `bottcg.com` / ข้อความ (ชื่อการ์ด หรือ รหัสชุด)
  * สคริปต์/Dashboard สรุป Meta: Top Archetypes, Card Inclusion Rate, สัดส่วน Cost/GEM ของเด็ค Top Cut
* **Definition of Done:** นำเข้าเด็ค Tournament ได้, Validator จับ Deck Error ได้แม่นยำตาม Floor Rules และดูรายงานสถิติ Meta ได้

---

### Phase 3: Statistical Simulator & Manual Playtest Sandbox
**เป้าหมาย:** จำลองความเสถียรของเด็ค (Monte Carlo) และทดลองเล่นเด็คกับเด็ค Tournament แบบ Manual ก่อนลงมือเขียน Effect การ์ดทุกใบ

* **3.1 Monte Carlo Opening Hand & Mulligan Simulator (`sim/monte_carlo.py`):**
  * จำลอง Game Setup ตาม Rulebook Ver. 3.2 (จั่ว 5 → Mulligan วางใต้ Deck → จั่วคืน → สับ Deck → Turn 1 ผู้เริ่มก่อนจั่ว 2)
  * จำลอง 10,000+ รอบ เพื่อคำนวณ: โอกาสเจอ Key Card เทิร์น 1, โอกาสจ่าย GEM ลง Avatar ได้ตาม Cost/สี (เช็กกฎห้ามจ่าย GEM เกิน), อัตรามือเน่า (Brick Rate)
* **3.2 Manual Playtest Engine / UI (Goldfish & 2-Player Sandbox):**
  * กระดาน 8 โซน (Avatar 4/6, Magic, Land Magic 1, Construct 3, Deck, Hell, Dark Dimension, LIFE 5)
  * บังคับใช้กฎพื้นฐาน (Turn Order, Draw Rule `<3→3 / >=3→1`, End Phase Hand Limit 7) โดยให้ผู้เล่นเลือกใช้เอฟเฟกต์เอง
* **Definition of Done:** รัน Monte Carlo วิเคราะห์เด็คได้ในไม่กี่วินาที และเปิดกระดาน Manual ทดสอบเด็คแข่งกับเด็ค Tournament ได้

---

### Phase 4: Full Rules Engine, Card Effect Scripts & AI Match Simulator
**เป้าหมาย:** จำลองการแข่งขันอัตโนมัติ (BO1 / BO3) ระหว่างเด็ค Tournament เพื่อวัด Matchup Winrate

* **4.1 Core Game State Machine (`engine/game_state.py`):**
  * Turn/Phase State Machine (`Draw → Main → Battle → End`, ข้าม Battle ใน Turn 1 ผู้เริ่มก่อน)
  * Cost Step & GEM Color/Overpay Validator
  * Magic 1/Turn Limit per Type & React Priority (ฝ่ายตรงข้ามก่อนเสมอ)
  * LIFO Effect Stack & All-or-Nothing Execution
  * Effect Layers 0–4 + Snapshot + ปัดเศษลงเมื่อหาร
  * Token, สถานะสาหัส, สถานะคู่หู, Win Conditions & BO3 Side Deck Swapping
* **4.2 Card Effect DSL / Registry (`cards/effects/`):**
  * เริ่มจาก **Meta Card Pool** (60–120 ใบที่ติด Top Tournament บ่อยที่สุด) แทนการเขียนทุกใบในเกมพร้อมกัน
  * แยก Effect เป็น Trigger + Condition + Cost (`:` ด้านหน้า) + Action
* **4.3 AI Player / Bot (`ai/`):**
  * ขั้น 1: **Heuristic / Rule-based Bot** (ประเมินบอร์ด, จ่าย GEM คุ้มสุด, เคลียร์ Avatar ก่อนตี LIFE)
  * ขั้น 2: **MCTS (Monte Carlo Tree Search)** เพื่อจำลอง Matchup ระหว่างเด็ค Tournament เป็นร้อย–พันเกม และสร้าง Matchup Matrix (Winrate %)
* **Definition of Done:** รันจำลองเด็ค A vs เด็ค B อัตโนมัติได้ครบจบเกมตามกฎ Ver. 3.2 และออกรายงาน Winrate ได้

---

## Tech Stack ที่แนะนำ (ตัดสินใจก่อนเริ่ม Phase 1)

* **แนะนำหลัก: Python 3.11+ & SQLite**
  * เหมาะมากทั้งงาน Scrape/Parse, SQLite, Monte Carlo Simulation, Rules Engine และ AI/MCTS
  * ทำ UI ภายหลังได้ด้วย **Streamlit** (เริ่มไวสำหรับ Dashboard + Deck Builder) หรือเชื่อม **FastAPI + Next.js** (ถ้าต้องการกระดานเล่นสวยๆ)
* **ทางเลือก: TypeScript (Node.js + Next.js + SQLite)**
  * เหมาะถ้าเน้นทำ Web App กระดานจำลองให้แชร์ Rules Engine เดียวกันระหว่างหน้าบ้านและหลังบ้าน

---

## แนวทางการแบ่งงานถ้าใช้ `/swarm`

| Worker Role | หน้าที่รับผิดชอบ | โฟลเดอร์ที่ดูแล |
| :--- | :--- | :--- |
| `db-architect` | ออกแบบ SQLite schema + migration + CRUD | `db/` |
| `card-ingestor` | สำรวจ & ดึงข้อมูลการ์ดจาก `bottcg.com/cards` + แท็ก Keyword | `scraper/`, `data/raw/` |
| `rules-validator` | เขียน Deck/Banlist Validator + Unit Tests ตาม Floor Rules | `engine/validator.py`, `tests/` |
| `sim-engineer` | เขียน Monte Carlo & Core Game State Machine | `sim/`, `engine/` |
