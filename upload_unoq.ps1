# One-click wireless (or USB) uploader for UNO Q Steering Firmware
$cli = "C:\Users\HP\AppData\Local\AppLab\resources\arduino\arduino-cli\arduino-cli.exe"
$cfg = "C:\Users\HP\AppData\Local\AppLab\a15\arduino-cli.yaml"
$sketch = "c:\Users\HP\Downloads\Steer_UNOQ\unoq_steering"
$adb = "C:\Users\HP\AppData\Local\Android\Sdk\platform-tools\adb.exe"

Write-Host "Checking for USB-connected UNO Q..." -ForegroundColor Cyan
$usbDevices = & $adb devices | Select-String "\tdevice$"
if ($usbDevices) {
    Write-Host "Found UNO Q over USB! Uploading directly..." -ForegroundColor Green
    & $cli --config-file $cfg upload --fqbn arduino:zephyr:unoq $sketch
    exit $LASTEXITCODE
}

Write-Host "UNO Q detected over Wi-Fi (network upload)." -ForegroundColor Cyan
$secPass = Read-Host "Enter your UNO Q board password" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secPass)
$plainPass = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
[Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)

& $cli --config-file $cfg upload --fqbn arduino:zephyr:unoq --port 192.168.1.19 --protocol network --upload-field "password=$plainPass" $sketch
