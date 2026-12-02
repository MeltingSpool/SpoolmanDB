## 📝 Description

<!-- Briefly describe the change. -->

---

## 📂 Type of Change

- [ ] ➕ **New Filament / Brand Data** (Adding brand new files/records)
- [ ] 🔧 **Data Correction / Update** (Fixing incorrect color hex, temperature, spelling, etc.)
- [ ] ⚙️ **Schema or Tooling** (Modifying json schemas or python compilation scripts)
- [ ] 📚 **Documentation** (Improving README, CONTRIBUTING, etc.)

---

## 🔍 Data Sources & Verification

<!-- Provide official manufacturer links or package/label evidence. PRs without verifiable sources may be delayed or closed. -->

- **Manufacturer Specs URL**: 
- **Other Evidence (optional)**: 

---

## 🧪 Verification Checklist

<!-- Please run the following validation checks locally before submitting. Check all that apply: -->

- [ ] **Data compiles successfully:** Ran `python scripts/compile_filaments.py` with no errors.
- [ ] **README snapshot is current:** Ran `python scripts/readme_snapshot.py --check` and passed.
- [ ] **Data and schemas validate:** Ran `python scripts/validate.py` and passed.
- [ ] **Regression tests pass:** Ran `python -m pytest -q` and passed.
- [ ] **Spoolman compatibility passes:** Ran `python scripts/check_spoolman_compat.py --mode stable` and passed.

---

## 📌 Additional Notes
<!-- Add any other context, compatibility concerns, or details here. -->
