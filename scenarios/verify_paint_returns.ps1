param([Parameter(Mandatory)][string]$Folder)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$Folder = (Resolve-Path -LiteralPath $Folder).Path
$root = [System.Windows.Automation.AutomationElement]::RootElement
$scope = [System.Windows.Automation.TreeScope]::Children
$all = [System.Windows.Automation.Condition]::TrueCondition
$records = @()
foreach ($name in 'returned.jpg','returned.png') {
    $path = Join-Path $Folder $name
    Start-Process mspaint.exe -ArgumentList ('"' + $path + '"') -WindowStyle Hidden
    $deadline = [DateTime]::UtcNow.AddSeconds(25)
    $window = $null
    while (!$window -and [DateTime]::UtcNow -lt $deadline) {
        Start-Sleep -Milliseconds 400
        $window = $root.FindAll($scope, $all) | Where-Object { $_.Current.Name -like "*$name*" -and (Get-Process -Id $_.Current.ProcessId -ErrorAction SilentlyContinue).ProcessName -match 'Paint' } | Select-Object -First 1
    }
    if (!$window) { throw "Paint did not display $name" }
    $records += @{file=$name; title=$window.Current.Name; app=(Get-Process -Id $window.Current.ProcessId).ProcessName}
}
$records | ConvertTo-Json | Set-Content (Join-Path $Folder 'paint.json') -Encoding utf8
