# Exporting seat-license holders from Microsoft Entra (Power Automate)

This guide builds a scheduled Power Automate flow that writes the members of your Microsoft Entra license groups
into one Excel workbook, one tab per license. The dashboard's `ai_seats` source (loader type `entra_groups`) reads
that workbook to show who holds an AI assistant seat license, by department and account status, without showing
who the people are.

The same flow works for any product whose seats are handed out through Entra groups.

## What the dashboard needs from the workbook

| Rule | Why |
|---|---|
| One tab per license group, each with "Seat" in its name: `Standard Seat - Primary`, `Premium Seat - Primary`, `Standard Seat - Regulated`, `Premium Seat - Regulated` | The loader takes the license from the word before "Seat" (Premium, otherwise Standard). A tab counts as the Regulated tenant when its name contains a keyword from the source option `regulated_keywords` (default `["regulated"]`); every other tab is the Primary tenant. Tabs without "Seat" in the name are ignored. |
| Row 1 holds the column names | Columns are found by name, in any order, ignoring case and spaces. |
| A `SnapshotDate` column | The dashboard shows "as of" from this date and warns when it is older than `stale_snapshot_days` (default 2). |
| `UserPrincipalName` | Used only to spot people who hold two licenses, then dropped. It is never shown or stored. |
| `Department`, `UserType`, `AccountEnabled`, `CompanyName`, `OfficeLocation`, `EmployeeType` | The only member details the dashboard keeps. |

If you run a single tenant, use only the two Primary tabs. If your second tenant has another name, either name the
tabs with it and list that word in `regulated_keywords`, or keep the tab names above.

### The privacy allowlist

The loader keeps only the columns listed in the source option `attributes`, which defaults to `Department`,
`UserType`, `AccountEnabled`, `CompanyName`, `OfficeLocation` and `EmployeeType`: details that describe a group of
people, not one person. Display name, user principal name, email, job title, user id, employee ID, phone and
manager never leave the loader, even if someone adds them to `attributes`. Any other column the flow writes is
ignored and named in a warning, so that adding it to the allowlist is a decision and not an accident.

The flow below therefore does not export names at all. The user principal name is exported for one purpose,
detecting a person who holds two licenses, and the loader drops it straight after that check.

## Before you start

1. **The Object ID of each license group.** In the Microsoft Entra admin center, open Groups, find each group and
   copy its Object ID. If you cannot open the admin center, ask your identity team for the IDs.
2. **A workbook in SharePoint or OneDrive.** Create an empty `.xlsx` file in a document library the flow owner can
   edit, for example `Seat License Entra Group Members.xlsx`. The script creates the tabs.
3. **Office Scripts in Excel for the web.** Open the workbook in the browser and look for the **Automate** tab. If
   it is missing, Office Scripts are turned off for your account and an administrator has to turn them on.

## Step 1: Add the script that writes a tab

The flow hands each group's member list to this script, which rewrites one tab in a single step. Adding rows one
at a time is far too slow for a group of more than a few hundred people.

1. Open the workbook in Excel for the web, go to **Automate**, then **New Script**.
2. Replace everything in the editor with the code below.
3. Name it **Write seat tab** and save it.

```typescript
/**
 * Rewrites one license tab with the members the flow found.
 * Refuses to write when the list is empty or less than half the size of the last one,
 * so a failed lookup never wipes good data. The flow run fails instead, and you get the email.
 */
function main(
  workbook: ExcelScript.Workbook,
  sheetName: string,
  tableName: string,
  snapshotDate: string,
  rowsJson: string
): number {
  const columns = ["SnapshotDate", "UserPrincipalName", "Department", "UserType",
                   "AccountEnabled", "CompanyName", "OfficeLocation", "EmployeeType"];
  const members: { [key: string]: string | boolean | null }[] = JSON.parse(rowsJson);

  let sheet = workbook.getWorksheet(sheetName);
  if (!sheet) { sheet = workbook.addWorksheet(sheetName); }

  const oldTables = sheet.getTables();
  const oldCount = oldTables.length > 0 ? oldTables[0].getRowCount() : 0;
  if (members.length === 0) {
    throw new Error(`No members found for ${sheetName}; the tab was left as it was.`);
  }
  if (oldCount > 20 && members.length < oldCount / 2) {
    throw new Error(`${sheetName}: ${members.length} members found, down from ${oldCount}. ` +
                    `Check the group, then delete the tab's rows by hand if the drop is real.`);
  }

  const values: (string | number | boolean)[][] = [columns];
  for (const m of members) {
    values.push([
      snapshotDate,
      (m.userPrincipalName as string) ?? "",
      (m.department as string) ?? "",
      (m.userType as string) ?? "",
      m.accountEnabled === null || m.accountEnabled === undefined ? "" : (m.accountEnabled as boolean),
      (m.companyName as string) ?? "",
      (m.officeLocation as string) ?? "",
      (m.employeeType as string) ?? "",
    ]);
  }

  oldTables.forEach(t => t.delete());
  sheet.getRange().clear(ExcelScript.ClearApplyTo.all);
  const range = sheet.getRangeByIndexes(0, 0, values.length, columns.length);
  range.setValues(values);
  sheet.addTable(range, true).setName(tableName);
  return members.length;
}
```

The script only touches the tab it is given. Anything else in the workbook stays as it is.

## Step 2: Build the flow

In Power Automate, choose **Create**, then **Scheduled cloud flow**. Name it "Seat license export".

**Trigger: Recurrence**
- Interval 1, Frequency Day.
- Time zone: yours.
- At these hours: the hours you want, for example `6, 12`. At these minutes: `0`.

**Four variables** (Initialize variable). Variables have to be set up at the top of the flow, not inside a loop:

| Name | Type | Value |
|---|---|---|
| `groups` | Array | the list below, with your Object IDs pasted in |
| `snapshotDate` | String | expression: `convertFromUtc(utcNow(), 'UTC', 'yyyy-MM-dd')` (replace `'UTC'` with your Windows time zone name) |
| `nextUrl` | String | leave empty |
| `members` | Array | `[]` |

```json
[
  {"groupId": "PRIMARY-STANDARD-OBJECT-ID",   "sheet": "Standard Seat - Primary",   "table": "tblPrimaryStandard"},
  {"groupId": "PRIMARY-PREMIUM-OBJECT-ID",    "sheet": "Premium Seat - Primary",    "table": "tblPrimaryPremium"},
  {"groupId": "REGULATED-STANDARD-OBJECT-ID", "sheet": "Standard Seat - Regulated", "table": "tblRegulatedStandard"},
  {"groupId": "REGULATED-PREMIUM-OBJECT-ID",  "sheet": "Premium Seat - Regulated",  "table": "tblRegulatedPremium"}
]
```

Table names must be unique in the workbook. Leave out the lines for groups you do not have.

**Apply to each**, over `variables('groups')`. Open its **Settings**, turn on **Concurrency control** and set
**Degree of parallelism** to 1, so the groups run one after another. Inside it:

1. **Set variable** `members` to `[]`.
2. **Set variable** `nextUrl` to this expression (one line):
   ```
   concat('https://graph.microsoft.com/v1.0/groups/', items('Apply_to_each')?['groupId'], '/transitiveMembers/microsoft.graph.user?$select=id,userPrincipalName,department,userType,accountEnabled,companyName,officeLocation,employeeType&$top=999')
   ```
   `transitiveMembers` includes people who are in the group through a nested group. Listing only direct members
   undercounts whenever groups are nested.
3. **Do until**, with the condition `nextUrl` **is equal to** an empty value. Under **Change limits**, set Count
   to 60. Entra returns at most 999 people per page, so this loop fetches page after page. Inside it:
   1. **Office 365 Groups: Send an HTTP request**. Rename it **Get members**.
      - Method: GET
      - URI: `variables('nextUrl')`
      - Header: `ConsistencyLevel` with value `eventual`
   2. **Compose**, renamed **Add page**: `union(variables('members'), body('Get_members')?['value'])`
   3. **Set variable** `members` to `outputs('Add_page')`. Power Automate does not let a variable refer to itself,
      so the Compose step does the joining.
   4. **Set variable** `nextUrl` to `coalesce(body('Get_members')?['@odata.nextLink'], '')`
4. **Excel Online (Business): Run script**, after the Do until loop (still inside Apply to each):
   - Location, Document Library, File: the workbook you created.
   - Script: **Write seat tab**
   - sheetName: `items('Apply_to_each')?['sheet']`
   - tableName: `items('Apply_to_each')?['table']`
   - snapshotDate: `variables('snapshotDate')`
   - rowsJson: `string(variables('members'))`

**Failure email**, after Apply to each (outside it):
- **Office 365 Outlook: Send an email (V2)** to yourself. Subject "Seat license export failed", body: a link to
  the flow's run history.
- On this step choose **Settings**, then **Run after**. Tick **has failed** and **has timed out**, and untick
  **is successful**. That way a stopped flow is noticed the same day.

## Step 3: Test it and connect the dashboard

1. Choose **Test**, then **Manually**, and run the flow.
2. Open the run. Each **Run script** step shows a result, which is the number of members it wrote. Compare the
   total with the number of seats on your invoice.
3. Make the workbook reachable from the computer that runs the dashboard (a synced OneDrive or SharePoint folder
   is enough) and point the `ai_seats` source at it in `config/sources.json`:
   ```json
   {"id": "ai_seats", "type": "entra_groups", "label": "AI assistant license holders (Entra groups)",
    "path": "path/to/synced/folder", "glob": "*Entra Group Members*.xlsx", "pick": "newest",
    "options": {"regulated_keywords": ["regulated"], "stale_snapshot_days": 2}}
   ```
4. Refresh the dashboard. The seats view should say "as of" today's date. A missing or empty tab is listed as a
   warning on the source.
5. Add a teammate as a **co-owner** of the flow, so it can be fixed when you are away.

## If something goes wrong

| What you see | What it means and what to do |
|---|---|
| **Get members** fails with 403, "Forbidden" or "Authorization_RequestDenied" | The Office 365 Groups connector may not be allowed to read these groups, or the member details, in your tenant. Use the **HTTP with Microsoft Entra ID (preauthorized)** connector with the same address (it needs a Power Automate Premium license), or ask your identity team for read access. |
| **Get members** says the address or segment is not supported | Same fix as above. As a stopgap you can change `transitiveMembers` to `members`, which works more widely but leaves out people in nested groups. |
| The run works, but Department or AccountEnabled are blank for everyone | The connection can see who is in the group but not those details. Same fix as the first row. |
| **Run script** says "No members found" or "down from" | The script's safeguard stopped it from replacing good data. Check the group's Object ID and its membership in Entra. If a big drop is real, clear that tab's rows by hand and run again. |
| **Run script** fails because the file is locked | Someone has the workbook open in desktop Excel with unsaved changes. Excel for the web is fine. Close it and run again. |
| The dashboard still shows the old date | Check that the file has synced to the computer that runs the dashboard, then refresh the data. |
| The dashboard warns about an unknown column | The flow writes a column that is not on the allowlist. Remove it from the script, or add it to the source option `attributes` if it does not identify a person. |

## If someone needs names in the workbook

Another use of the same file may need names. You can add `displayName,mail` to the `$select` list in step 2 and
the matching columns to the script; the dashboard ignores them either way. Think first about who can open the
workbook: a list of named license holders is personal data, and it is safer to keep such a list in a separate
file with tighter access.
