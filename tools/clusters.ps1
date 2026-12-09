param(
  [Parameter(Mandatory=$true)][string]$Path,
  [int[]]$Rows,
  [int]$LumThreshold = 150,
  [int]$MinRun = 2
)
Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Bitmap]::FromFile($Path)
$w = $img.Width; $h = $img.Height
$rect = New-Object System.Drawing.Rectangle(0,0,$w,$h)
$bd = $img.LockBits($rect, [System.Drawing.Imaging.ImageLockMode]::ReadOnly, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
$stride = $bd.Stride
$bytes = New-Object byte[] ($stride * $h)
[System.Runtime.InteropServices.Marshal]::Copy($bd.Scan0, $bytes, 0, $bytes.Length)
$img.UnlockBits($bd)
$img.Dispose()

foreach ($y in $Rows) {
  if ($y -lt 0 -or $y -ge $h) { continue }
  $clusters = New-Object System.Collections.Generic.List[string]
  $start = -1; $count = 0
  for ($x=0; $x -lt $w; $x++) {
    $off = ($y * $stride) + ($x * 4)
    $lum = [math]::Round(0.299*$bytes[$off+2] + 0.587*$bytes[$off+1] + 0.114*$bytes[$off])
    $dark = ($lum -lt $LumThreshold)
    if ($dark) { if ($start -lt 0) { $start = $x }; $count++ }
    else {
      if (($start -ge 0) -and ($count -ge $MinRun)) { $clusters.Add(("$start-" + ($x-1))) }
      $start = -1; $count = 0
    }
  }
  if (($start -ge 0) -and ($count -ge $MinRun)) { $clusters.Add(("$start-" + ($w-1))) }
  if ($clusters.Count -gt 0) {
    "y={0,3}: {1}" -f $y, ($clusters -join ",")
  }
}
