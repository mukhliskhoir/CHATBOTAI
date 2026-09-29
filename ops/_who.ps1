$p = Get-CimInstance Win32_Process -Filter 'ProcessId=9876'
"PID 9876"
"name: " + $p.Name
"start: " + $p.CreationDate
"owner: " + (Invoke-CimMethod -InputObject $p -MethodName GetOwner).User + " @ " + (Invoke-CimMethod -InputObject $p -MethodName GetOwner).Domain
"parent PID: " + $p.ParentProcessId
$pp = Get-CimInstance Win32_Process -Filter "ProcessId=$($p.ParentProcessId)" -EA SilentlyContinue
if ($pp) { "parent: " + $pp.Name }
"cmdline: " + $p.CommandLine
