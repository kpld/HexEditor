param(
  [Parameter(Mandatory=$true)][string]$Path,
  [Parameter(Mandatory=$true)][int]$X,
  [Parameter(Mandatory=$true)][int]$Y,
  [Parameter(Mandatory=$true)][int]$W,
  [Parameter(Mandatory=$true)][int]$H,
  [int]$CellW = 2,
  [int]$CellH = 2,
  [switch]$Color   # append dominant color hex per cell-run
)
Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Bitmap]::FromFile($Path)
$rect = New-Object System.Drawing.Rectangle(0,0,$img.Width,$img.Height)
$bmpData = $img.LockBits($rect, [System.Drawing.Imaging.ImageLockMode]::ReadOnly, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
$stride = $bmpData.Stride
$bytes = New-Object byte[] ($stride * $img.Height)
[System.Runtime.InteropServices.Marshal]::Copy($bmpData.Scan0, $bytes, 0, $bytes.Length)
$img.UnlockBits($bmpData)
$img.Dispose()

# chars from dark to light
$chars = "@%#*+=-:. ".ToCharArray()   # index 0 darkest
$out = New-Object System.Text.StringBuilder
[void]$out.AppendLine("=== rect($X,$Y ${W}x${H} cell ${CellW}x${CellH} ===")
for ($cy = $Y; $cy -lt ($Y+$H); $cy += $CellH) {
  $line = New-Object System.Text.StringBuilder
  for ($cx = $X; $cx -lt ($X+$W); $cx += $CellW) {
    $minLum = 255
    $sumR=0;$sumG=0;$sumB=0;$n=0
    for ($yy=$cy; $yy -lt [math]::Min($cy+$CellH,$Y+$H); $yy++) {
      for ($xx=$cx; $xx -lt [math]::Min($cx+$CellW,$X+$W); $xx++) {
        $off = $yy*$script:stride + $xx*4
        $b=$bytes[$off];$g=$bytes[$off+1];$r=$bytes[$off+2]
        $lum = [math]::Round(0.299*$r+0.587*$g+0.114*$b)
        if ($lum -lt $minLum) { $minLum=$lum }
        $sumR+=$r;$sumG+=$g;$sumB+=$b;$n++
      }
    }
    $idx = [math]::Min($chars.Length-1, [int]($minLum / (256 / $chars.Length)))
    [void]$line.Append($chars[$idx])
  }
  [void]$out.AppendLine($line.ToString())
}
$out.ToString()
