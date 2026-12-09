param(
  [Parameter(Mandatory=$true)][string]$Path,
  [int]$Step = 1
)
Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Bitmap]::FromFile($Path)
$w = $img.Width; $h = $img.Height
$rect = New-Object System.Drawing.Rectangle(0,0,$w,$h)
$bmpData = $img.LockBits($rect, [System.Drawing.Imaging.ImageLockMode]::ReadOnly, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
$stride = $bmpData.Stride
$bytes = New-Object byte[] ($stride * $h)
[System.Runtime.InteropServices.Marshal]::Copy($bmpData.Scan0, $bytes, 0, $bytes.Length)
$img.UnlockBits($bmpData)

function Get-Pixel([int]$x,[int]$y) {
  $off = $y*$script:stride + $x*4
  $b = $script:bytes[$off]; $g = $script:bytes[$off+1]; $r = $script:bytes[$off+2]
  return @($r,$g,$b)
}

# Row run-length summary
"=== IMAGE: $Path ($w x $h) ==="
$prevKey = $null
$runStart = 0
for ($y=0; $y -lt $h; $y += $Step) {
  $sumR=0.0;$sumG=0.0;$sumB=0.0
  $minL=255; $maxL=0; $dark=0; $nonBg=0
  $firstR=0;$firstG=0;$firstB=0
  for ($x=0; $x -lt $w; $x++) {
    $p = Get-Pixel $x $y
    $r=$p[0];$g=$p[1];$b=$p[2]
    if ($x -eq 0) { $firstR=$r;$firstG=$g;$firstB=$b }
    $sumR+=$r;$sumG+=$g;$sumB+=$b
    $lum = [math]::Round(0.299*$r + 0.587*$g + 0.114*$b)
    if ($lum -lt $minL) { $minL=$lum }
    if ($lum -gt $maxL) { $maxL=$lum }
    if ($lum -lt 80) { $dark++ }
    if ($x -eq 0) { } 
  }
  $meanR=[int]($sumR/$w); $meanG=[int]($sumG/$w); $meanB=[int]($sumB/$w)
  $key = "{0:X2}{1:X2}{2:X2}|{3}|{4}|{5}" -f $meanR,$meanG,$meanB,[int]($minL/8),[int]($maxL/8),[int]($dark/30)
  if ($key -ne $prevKey) {
    if ($prevKey -ne $null -and ($y - $runStart) -ge 1) {
      "rows {0,4}-{1,4}  mean=#{2:X2}{3:X2}{4:X2}  lum {5,3}-{6,3}  darkPx/row~{7}" -f $runStart,($y-1),$lastR,$lastG,$lastB,$lastMin,$lastMax,$lastDark
    }
    $runStart = $y
    $prevKey = $key
    $script:lastR=$meanR;$script:lastG=$meanG;$script:lastB=$meanB;$script:lastMin=$minL;$script:lastMax=$maxL;$script:lastDark=$dark
  } else {
    $script:lastMin=$minL;$script:lastMax=$maxL;$script:lastDark=$dark
    $script:lastR=$meanR;$script:lastG=$meanG;$script:lastB=$meanB
  }
}
"rows {0,4}-{1,4}  mean=#{2:X2}{3:X2}{4:X2}  lum {5,3}-{6,3}  darkPx/row~{7}" -f $runStart,($h-1),$lastR,$lastG,$lastB,$lastMin,$lastMax,$lastDark
$img.Dispose()
