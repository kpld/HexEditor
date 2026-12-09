param(
  [Parameter(Mandatory=$true)][string]$Path,
  [int[]]$SampleX = @(20, 300, 550, 800, 1050)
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

function HexAt([int]$x,[int]$y) {
  $off = ($y*$script:stride) + ($x*4)
  return ("{0:X2}{1:X2}{2:X2}" -f $bytes[$off+2],$bytes[$off+1],$bytes[$off])
}

$prevKey = $null
$runStart = 0
$last = @()
for ($y=0; $y -lt $h; $y++) {
  $vals = @(); foreach ($sx in $SampleX) { $vals += (HexAt $sx $y) }
  $key = $vals -join "|"
  if ($key -ne $prevKey) {
    if ($null -ne $prevKey) {
      "rows {0,3}-{1,3}: {2}" -f $runStart, ($y-1), ($last -join "  ")
    }
    $runStart = $y; $prevKey = $key; $last = $vals
  }
}
"rows {0,3}-{1,3}: {2}" -f $runStart, ($h-1), ($last -join "  ")
