# Battle of Talingchan (BOT TCG) — Project Guidelines for AI Agents

เอกสารนี้เป็นกฎกลางสำหรับ AI Agent และ Swarm Worker ทุกตัวที่ทำงานในโปรเจกต์ `d:\Project\Talingchan`

## 1. เอกสารอ้างอิงที่ต้องอ่านก่อนแก้โค้ด (Source of Truth)

ทุกครั้งที่ออกแบบ Schema, เขียน Deck Validator, หรือเขียน Game Rules Engine **ต้องอ้างอิงไฟล์ต่อไปนี้เสมอ ห้ามเดากฎเอง**:

1. **กฎการเล่นหลัก (Rulebook Ver. 3.2):** `docs/rules/rulebook_v3.2.md`
2. **กฎการแข่งขัน (Floor Rules):** `docs/rules/tournament_rules.md`
3. **โครงสร้างการ์ดบาป (Banlist):** `data/banlists/schema.json` และไฟล์ Banlist ตามเดือนใน `data/banlists/`
4. **แผนพัฒนาโปรเจกต์:** `PLAN.md`

## 2. กฎสำคัญของเกมที่ห้ามละเมิดในโค้ด

* **Deck Rules:** Main Deck **50 ใบพอดี**, LIFE Card **5 ใบชื่อไม่ซ้ำ**, ซ้ำชื่อได้สูงสุด **4 ใบ** (นับรวม Main + Side ใน BO3), ต้องมี `Only #1` 1 ใบ (รองรับข้อยกเว้น 50 ใบ และ Only #1 มากกว่า 1 ใบ), ห้ามการ์ดสัญลักษณ์ **“ลำเอียง”**
* **Card Name Aliasing:** แยกความต่างระหว่าง `#การ์ดใบนี้นับว่าเป็น "..."` (ชื่อเสริม — ใส่รวมกับชื่อหลักได้ถึง 8 ใบ) กับ `#การ์ดใบนี้นับเป็นชื่อ ...` (ชื่อหลักร่วม — นับรวม 4 ใบ)
* **Banlist (การ์ดบาป):** มีผลกับ **Side Deck** ด้วย และต้องรองรับทั้ง 4 ประเภท (`banned`, `limited_1`, `limited_2`, `choice_groups` "เลือกใส่", `deck_constraints` เงื่อนไขทั้งเด็ค)
* **Core Engine Rules:**
  * 8 โซน (4 โซนในสนาม: Avatar สูงสุด 4 / รวม Token 6, Magic ไม่จำกัด, Land Magic 1 ใบร่วมกัน, Construct สูงสุด 3 ชื่อไม่ซ้ำ)
  * จ่าย GEM: ห้ามจ่ายเพิ่มเมื่อ GEM รวมครบ Cost แล้ว, GEM 0 จ่ายไม่ได้, 1 การจ่ายต่อ 1 ใบ
  * Magic Limit: ใช้ได้ประเภทละ **1 ครั้ง/เทิร์น** (Normal, Modification, React, Land)
  * Resolution: **LIFO** (หลังสุดออกผลก่อน), Cost หน้า `:` แทรกไม่ได้, **All-or-Nothing**
  * Effect Layers: คำนวณตามลำดับ Layer `0 → 1 → 2 → 3 (Snapshot) → 4 (Net Power)` และหารปัดเศษลงเสมอ

## 3. แนวทางการพัฒนา (Engineering Standards)

* **ห้ามเดาชื่อการ์ดหรือ `card_id`:** ข้อมูลการ์ดทุกใบใน Banlist หรือ Test Fixture ต้องอ้างอิงจากฐานข้อมูลการ์ดจริงเท่านั้น
* **Versioned Data:** Banlist และ Tournament ต้องผูกกับ `banlist_version` เสมอ เพื่อให้จำลองเด็คจากยุค Meta เก่าได้
* **Testing:** ทุกกฎใน `Deck Validator` และ `Rules Engine` ต้องมี Unit Test กำกับ โดยเฉพาะ Edge Case จากตัวอย่าง (`Ex.`) ใน Rulebook Ver. 3.2
