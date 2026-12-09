param(
  [Parameter(Mandatory=$true)][string]$Path,
  [Parameter(Mandatory=$true)][int[]]$Rows,
  [int[]]$SampleX = @(10, 100, 300, 500, 700, 850, 950, 1090),
  [int]$LumThreshold = 150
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
  $parts = @()
  foreach ($sx in $SampleX) {
    $off = ($y*$stride) + ($sx*4)
    $r=$bytes[$off+2];$g=$bytes[$off+1];$b=$bytes[$off]
    $parts += ("{0:X2}{1:X2}{2:X2}" -f $r,$g,$b)
  }
  "y={0,3}: {1}" -f $y, ($parts -join " ")
}
