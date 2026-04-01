# ApexSummitAILocation - DFS Flow Diagram

## Input References

- XML: `ApexSummitAILocation.txt`
- Screenshot: `assets/c__Users_Kiran.Kaluva_AppData_Roaming_Cursor_User_workspaceStorage_1085e129ba1f8c223201c699ee1dd756_images_image-cd342946-db1c-4109-84c9-a494c69d9ca5.png`

---

## DFS Diagram (Graph View)

```mermaid
flowchart LR
  A1[shape1 Start] --> A35[shape35 Set Process Props]
  A35 --> A34[shape34 Branch 2]
  A34 -->|1| A3[shape3 TryCatch]
  A34 -->|2| P39[shape39 Status Decision]

  %% Status branch from shape34
  P39 -->|True Failed| P38[shape38 Set Failed Props]
  P39 -->|False Success| P40[shape40 Set Success Props]
  P38 --> P41[shape41 ProcessRoute HR_Process_Notification_Update]
  P40 --> P41
  P41 --> P37[shape37 Stop]

  %% Try/Catch
  A3 -->|Try/default| A2[shape2 Branch 6]
  A3 -->|Catch/error| E36[shape36 Set Error Props]
  E36 --> E33[shape33 Stop]

  %% shape2 branch 1 (auth token)
  A2 -->|1| B42[shape42 Message APIKEY JSON]
  B42 --> B43[shape43 Set DDP_ResourcePath Auth]
  B43 --> B5[shape5 HTTP Send Auth]
  B5 --> B49[shape49 Set JWT + TokenTime]
  B49 --> B8[shape8 Notify]
  B8 --> B9[shape9 Stop]

  %% shape2 branch 2 (paging + cache load)
  A2 -->|2| C21[shape21 Set Auth + ResourcePath]
  C21 --> C20[shape20 HTTP Get]
  C20 --> C47[shape47 nextPageURL != empty]
  C47 -->|True| C44[shape44 Set NextURL + BaseURL]
  C47 -->|False| C19[shape19 JSON Split]
  C44 --> C84[shape84 Groovy Extract Relative Path]
  C84 --> C48[shape48 Notify]
  C48 --> C45[shape45 Branch 2]
  C45 -->|1| C19
  C45 -->|2| C20
  C19 --> C18[shape18 Cache Load 860f...]

  %% shape2 branch 3 (cache transform load)
  A2 -->|3| D53[shape53 Cache Retrieve 860f...]
  D53 --> D52[shape52 Combine JSON]
  D52 --> D51[shape51 Map]
  D51 --> D55[shape55 Split FF]
  D55 --> D54[shape54 Cache Load d731...]

  %% shape2 branch 4 (per-entry decision flow)
  A2 -->|4| F12[shape12 Split XML Report_Entry]
  F12 --> F15[shape15 FlowControl forEach]
  F15 --> F50[shape50 Branch 2]

  %% shape50 branch 1 (token refresh decision)
  F50 -->|1| G61[shape61 Decision token older than 40m]
  G61 -->|True refresh| G66[shape66 Message APIKEY JSON]
  G61 -->|False| G62[shape62 Stop]
  G66 --> G63[shape63 Set Auth ResourcePath]
  G63 --> G67[shape67 HTTP Send Auth]
  G67 --> G65[shape65 Set JWT + TokenTime]
  G65 --> G64[shape64 Stop]

  %% shape50 branch 2 (upsert path)
  F50 -->|2| H83[shape83 Set DPP_Name]
  H83 --> H11[shape11 Decision Building exists]
  H11 -->|True| H23[shape23 Set Auth+AutoID+ResourcePath]
  H11 -->|False| H26[shape26 Map Create]

  %% update branch
  H23 --> H25[shape25 Map Update]
  H25 --> H69[shape69 Branch 2]
  H69 -->|1| H71[shape71 Search/Replace]
  H71 --> H70[shape70 Set DPP_Request UPDATE]
  H70 --> H72[shape72 Stop]
  H69 -->|2| H24[shape24 HTTP Send Update]
  H24 --> H77[shape77 HTTP Status == 200]

  %% create branch
  H26 --> H68[shape68 Branch 2]
  H68 -->|1| H73[shape73 Search/Replace]
  H73 --> H74[shape74 Set DPP_Request CREATE]
  H74 --> H75[shape75 Stop]
  H68 -->|2| H28[shape28 Set Auth+ResourcePath]
  H28 --> H27[shape27 HTTP Send Create]
  H27 --> H77

  %% response handling for HTTP create/update
  H77 -->|True| H82[shape82 Stop]
  H77 -->|False| H76[shape76 Search/Replace]
  H76 --> H80[shape80 Set DPP_Response]
  H80 --> H81[shape81 Message {}]
  H81 --> H79[shape79 Map]
  H79 --> H78[shape78 Cache Load 98ee...]

  %% shape2 branch 5
  A2 -->|5| J22[shape22 Cache Remove 860f...]

  %% shape2 branch 6
  A2 -->|6| K58[shape58 Cache Retrieve 98ee...]
  K58 --> K57[shape57 Combine FF]
  K57 --> K60[shape60 Set SFTP Dir+Filename]
  K60 --> K56[shape56 SFTP Send]
  K56 --> K59[shape59 Stop]
```

---

## Deterministic DFS Traversal Order

Use this fixed edge priority:

1. `default` / `Try`
2. numbered branches (`1`, `2`, ...)
3. `true`
4. `false`
5. `error` / `Catch`

Suggested DFS root and sequence:

1. `shape1 -> shape35 -> shape34`
2. Visit `shape34:1 -> shape3 (Try before Catch)`
3. Visit `shape3:Try -> shape2`
4. Visit `shape2` branches in order `1..6`
5. For decisions, visit `True` then `False`
6. Visit `shape3:Catch` after all Try subtree paths
7. Visit `shape34:2` status branch (`shape39`)

Loop handling:

- Loop exists in pagination path:
  - `shape45:2 -> shape20 -> shape47:True -> shape44 -> shape84 -> shape48 -> shape45`
- In DFS implementation, track `visitedEdgesInPath`; when same edge is seen in the current recursion path, annotate as `LOOP` and stop that branch expansion.

---

## Path Groups You Should Emit from DFS

- **Auth bootstrap path**: token acquisition (`shape42...shape9`)
- **Paged fetch path**: API pagination + cache load (`shape21...shape18`) with loop
- **Transform/cache enrichment path**: (`shape53...shape54`)
- **Per-entry upsert path**: split + token refresh + update/create branches (`shape12...shape78`)
- **Finalize file export path**: cache retrieve + combine + SFTP (`shape58...shape59`)
- **Error path**: catch to stop (`shape36...shape33`)
- **Notification route path**: success/failure decision to common process route (`shape39...shape37`)

