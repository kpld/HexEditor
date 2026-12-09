param([Parameter(Mandatory=$true)][string]$Path, [int]$Thresh = 80)
Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Bitmap]::FromFile($Path)
$w = $img.Width; $h = $img.Height
# per-row dark pixel min/max in bands
$rows = @{}
for ($y=0; $y -lt $h; $y++) {
  $minX = -1; $maxX = -1; $cnt = 0
  for ($x=0; $x -lt $w; $x++) {
    $p = $img.GetPixel($x,$y)
    $l = 0.299*$p.R + 0.587*$p.G + 0.114*$p.B
    if ($l -lt $Thresh) { if ($minX -lt 0) { $minX = $x }; $maxX = $x; $cnt++ }
  }
  $rows[$y] = @($minX,$maxX,$cnt)
}
# group consecutive rows with similar ranges into blobs (print summary)
$prevMin=-999; $prevMax=-999; $start=-1; $prevCnt=0; $prevY=-2
foreach ($y in ($rows.Keys | Sort-Object)) {
  $r = $rows[$y]
  $cont = (($r[0] -ge ($prevMin-30)) -and ($r[0] -le ($prevMax+30))) -or (($r[1] -ge ($prevMin-30)) -and ($r[1] -le ($prevMax+30)))
  $adjacent = ($y - $prevY) -le 2
  if (-not $start) { }
  if (($start -ge 0) -and ((-not $cont) -or (-not $adjacent))) {
    "blob y=$start-$prevY  x=$prevMin-$prevMax  (last row darkpx=$prevCnt)"
    $start = -1
  }
  if ($start -lt 0) { $start = $y; $prevMin = $r[0]; $prevMax = $r[1] }
  else { if ($r[0] -ge 0 -and $r[0] -lt $prevMin) { $prevMin = $r[0] }; if ($r[1] -ge 0 -and $r[1] -gt $prevMax) { $prevMax = $r[1] } }
  $prevCnt = $r[2]; $prevY = $y
}
if ($start -ge 0) { "blob y=$start-$prevY  x=$prevMin-$prevMax  (last row darkpx=$prevCnt)" }
$img.Dispose()
