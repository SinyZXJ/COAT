param([Parameter(Mandatory)][string]$Folder)
$ErrorActionPreference = 'Stop'
$Folder = (Resolve-Path -LiteralPath $Folder).Path
$evidence = [ordered]@{}
$deck = Get-Item -LiteralPath (Join-Path $Folder 'returned.pptx')
$powerPointWasRunning = [bool](Get-Process POWERPNT -ErrorAction SilentlyContinue)
$powerpoint = New-Object -ComObject PowerPoint.Application
$previousSecurity = $powerpoint.AutomationSecurity
try {
    $powerpoint.AutomationSecurity = 3
    $presentation = $powerpoint.Presentations.Open($deck.FullName, -1, 0, 0)
    try {
        $title = $presentation.Slides.Item(2).Shapes.Title.TextFrame.TextRange.Text
        if ($presentation.Slides.Count -ne 2 -or $title -ne 'Open at ten') { throw 'Unexpected returned slide content.' }
        $evidence.PowerPoint = @{version=$powerpoint.Version; file=$deck.Name; slides=2; secondTitle=$title}
        $presentation.Slides.Item(2).Export((Join-Path $Folder 'pptx-slide-2.png'), 'PNG', 800, 600)
    } finally { $presentation.Close() }
} finally {
    $powerpoint.AutomationSecurity = $previousSecurity
    if (!$powerPointWasRunning -and $powerpoint.Presentations.Count -eq 0) { $powerpoint.Quit() }
}
$source = Get-Item -LiteralPath (Join-Path $Folder 'returned.docx')
$word = New-Object -ComObject Word.Application
try {
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3
    $doc = $word.Documents.Open($source.FullName, $false, $true, $false)
    try {
        $revisions = @($doc.Revisions | ForEach-Object { @{type=[int]$_.Type; text=$_.Range.Text; author=$_.Author} })
        if ($revisions.Count -ne 2 -or ('Open at ten' -notin $revisions.text) -or ('Open at nine' -notin $revisions.text)) { throw 'Expected insertion and deletion in Word.' }
        $evidence.Word = @{version=$word.Version; file=$source.Name; revisions=$revisions}
    } finally { $doc.Close(0) }
} finally { $word.Quit() }
$evidence | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $Folder 'office.json') -Encoding utf8
