# Usage: convert_office.ps1 -Work <work folder>
# Converts the old Office files (.doc, .rtf, .xls) of the collection to UTF-8 text in <work folder>\conv\<id>.txt,
# where extract_text.py picks them up. Needs Microsoft Word and Excel on this computer (Windows only).
# The files to convert are read from inventory.json (new, first copies only); <id> is the SHA-1 of the inventory
# key (name|size), the same id extract_text.py uses. To convert a hand-picked list instead, put a file
# office_list.tsv in the work folder with one line per file: <id><tab><ext><tab><full path>.
# Source files are opened read-only and never saved: the text of a Word file is read and written out, and each
# Excel sheet's used range is exported (up to 400 rows and 40 columns).
param([string]$Work = (Get-Location).Path)
$ErrorActionPreference = 'Continue'
$here = (Resolve-Path -LiteralPath $Work).Path
$conv = Join-Path $here 'conv'
New-Item -ItemType Directory -Force -Path $conv | Out-Null
$listPath = Join-Path $here 'office_list.tsv'
if (Test-Path -LiteralPath $listPath) {
  $rows = Get-Content -LiteralPath $listPath -Encoding UTF8 | Where-Object { $_ -match '\S' }
} else {
  $inv = Get-Content -LiteralPath (Join-Path $here 'inventory.json') -Raw -Encoding UTF8 | ConvertFrom-Json
  $sha = [System.Security.Cryptography.SHA1]::Create()
  $rows = @()
  foreach ($f in $inv.files) {
    if (-not $f.key -or -not $f.new -or -not $f.canonical) { continue }
    if (@('doc', 'rtf', 'xls') -notcontains $f.ext) { continue }
    $hash = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes([string]$f.key))
    $fid = -join ($hash | ForEach-Object { $_.ToString('x2') })
    $rows += ($fid + "`t" + $f.ext + "`t" + (Join-Path $inv.root ($f.rel -replace '/', '\')))
  }
}
$word = $null; $xl = $null
$done = 0; $fail = 0
foreach ($row in $rows) {
  $parts = $row -split "`t"
  $id = $parts[0]; $ext = $parts[1]; $path = $parts[2]
  $out = Join-Path $conv ($id + '.txt')
  if (Test-Path -LiteralPath $out) { continue }
  try {
    if ($ext -eq 'doc' -or $ext -eq 'rtf') {
      if (-not $word) { $word = New-Object -ComObject Word.Application; $word.Visible = $false; $word.DisplayAlerts = 0 }
      # Open(FileName, ConfirmConversions, ReadOnly, AddToRecentFiles, PasswordDocument)
      $doc = $word.Documents.Open($path, $false, $true, $false, 'x-no-password')
      $text = $doc.Content.Text
      $doc.Close(0)
      [System.IO.File]::WriteAllText($out, ("SOURCE-CONVERTED`r`n" + ($text -replace "`r", "`n")), [System.Text.Encoding]::UTF8)
    } elseif ($ext -eq 'xls') {
      if (-not $xl) { $xl = New-Object -ComObject Excel.Application; $xl.Visible = $false; $xl.DisplayAlerts = $false; $xl.AskToUpdateLinks = $false }
      # Open(FileName, UpdateLinks, ReadOnly, Format, Password)
      $wb = $xl.Workbooks.Open($path, 0, $true, 5, 'x-no-password')
      $sb = New-Object System.Text.StringBuilder
      foreach ($ws in $wb.Worksheets) {
        [void]$sb.AppendLine('=== sheet ' + $ws.Name + ' ===')
        $ur = $ws.UsedRange
        $nr = [Math]::Min($ur.Rows.Count, 400); $nc = [Math]::Min($ur.Columns.Count, 40)
        if ($nr -ge 1 -and $nc -ge 1) {
          $vals = $ur.Range($ur.Cells.Item(1, 1), $ur.Cells.Item($nr, $nc)).Value2
          for ($r = 1; $r -le $nr; $r++) {
            $line = @()
            for ($c = 1; $c -le $nc; $c++) {
              if ($nr -eq 1 -and $nc -eq 1) { $v = $vals } else { $v = $vals[$r, $c] }
              $line += [string]$v
            }
            $joined = ($line -join "`t")
            if ($joined.Trim().Length -gt 0) { [void]$sb.AppendLine($joined) }
          }
        }
      }
      $wb.Close($false)
      [System.IO.File]::WriteAllText($out, $sb.ToString(), [System.Text.Encoding]::UTF8)
    } else { continue }
    $done++
  } catch {
    $fail++
    Write-Output ("FAIL " + $path + " :: " + $_.Exception.Message)
  }
}
if ($word) { $word.Quit(); [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) }
if ($xl) { $xl.Quit(); [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($xl) }
Write-Output ("converted " + $done + ", failed " + $fail)
