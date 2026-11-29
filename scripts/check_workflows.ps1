# List every GitHub Actions workflow and flag the "escape hatches" the assignment forbids
# (continue-on-error, "|| true"). Run from the repository root:  .\scripts\check_workflows.ps1
$found = $false
Get-ChildItem .github\workflows\*.yml | ForEach-Object {
    $name = $_.Name
    $hits = Select-String -Path $_.FullName -Pattern "continue-on-error", "\|\| *true", "\|\| *exit 0"
    if ($hits) {
        $found = $true
        Write-Host "PROBLEM in $name" -ForegroundColor Red
        $hits | ForEach-Object { Write-Host ("  line {0}: {1}" -f $_.LineNumber, $_.Line.Trim()) }
    } else {
        Write-Host "ok      $name"
    }
}
if ($found) { exit 1 }
