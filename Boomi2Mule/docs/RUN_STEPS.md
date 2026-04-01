# Steps to Run the Migration in Terminal

## What the tool does

- **Input:** A **ZIP file** (Boomi export) or a **folder** that contains Boomi process **XML** files.
- **Output:** A **Mule 4 project** in your target directory (flows, config, DWL, docs).  
- **No JSON** is required from you. JSON is only used internally; you only give ZIP or folder of XML and get Mule 4 out.

---

## Prerequisites

- Python 3.10 or higher
- Terminal: PowerShell or Command Prompt (Windows), or bash (Mac/Linux)

---

## Step 1: Open terminal and go to the project folder

**Windows (PowerShell or CMD):**
```powershell
cd C:\Users\Kiran.Kaluva\Documents\Boomi2Mule
```

**Mac/Linux:**
```bash
cd /path/to/Boomi2Mule
```

---

## Step 2: Install the package (one-time)

```bash
pip install -e .
```

You should see `Successfully installed boomi-mule-migrator`.

---

## Step 3: Run the migration (ZIP or folder of XML → Mule 4)

Use **one** of these, depending on how you have your Boomi export:

**If you have a Boomi export ZIP:**
```bash
boomi-mule migrate full C:\path\to\your\boomi_export.zip --out C:\path\to\mule_output
```

**If you have a folder that contains Boomi process .xml files:**
```bash
boomi-mule migrate full C:\path\to\folder_with_xml --out C:\path\to\mule_output
```

Example with relative paths:
```bash
boomi-mule migrate full ./my_boomi_export.zip --out ./mule4_project
```

The tool will:
1. Read the ZIP or folder and find process XML files
2. Convert them to Mule 4 (flows, config, DWL, docs)
3. Write the Mule 4 project under the `--out` directory

---

## Step 4: Check the output

Under your output directory you get one folder per process, e.g.:

- `mule_output/OrderSync/` (or your process name)
  - `src/main/mule/*.xml` – Mule flows
  - `src/main/resources/config.yaml` – config
  - `src/main/resources/dwl/*.dwl` – DataWeave
  - `docs/migration-notes.md` – migration notes

---

## Quick reference

| What you have | Command |
|---------------|--------|
| Boomi export **ZIP** | `boomi-mule migrate full path/to/export.zip --out path/to/output` |
| **Folder** with Boomi **XML** files | `boomi-mule migrate full path/to/folder --out path/to/output` |
| Skip docs | Add `--no-docs` |
| Skip validation | Add `--no-validate` |
| Save IR as JSON (debug only) | Add `--save-analysis` |
| Help | `boomi-mule --help` or `boomi-mule migrate full --help` |

---

## Why JSON was mentioned before

- The tool can also accept a single **.json** file (e.g. `data/samples/process_sample.json`) for **testing** without a real Boomi export. That is only a convenience sample.
- **Your normal use:** give a **ZIP** or **folder of XML** → get **Mule 4**. No JSON needed.
