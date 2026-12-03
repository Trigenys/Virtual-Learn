# Isolated Windows runner qualification. No changes to machine-wide or production ACLs.
$ErrorActionPreference = 'Stop'
$root = Join-Path ([System.IO.Path]::GetTempPath()) ('vl-st06-acl-' + [guid]::NewGuid().ToString('N'))
$current = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
$system = [System.Security.Principal.SecurityIdentifier]::new('S-1-5-18')
$everyone = [System.Security.Principal.SecurityIdentifier]::new('S-1-1-0')
$inherit = [System.Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'
$propagate = [System.Security.AccessControl.PropagationFlags]::None
$allow = [System.Security.AccessControl.AccessControlType]::Allow
function Rule($sid, $rights) {
    return [System.Security.AccessControl.FileSystemAccessRule]::new($sid, $rights, $inherit, $propagate, $allow)
}
function Assert-PrivateAcl($target, [bool]$requireProtected) {
    $acl = Get-Acl -LiteralPath $target
    if ($requireProtected -and -not $acl.AreAccessRulesProtected) { throw 'ACL inheritance not disabled' }
    $rules = @($acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
    if ($rules.Count -eq 0) { throw 'ACL unexpectedly empty' }
    $ids = @($current.Value, $system.Value)
    foreach ($entry in $rules) {
        if ($entry.IdentityReference.Value -notin $ids -or $entry.AccessControlType -ne $allow) { throw 'unexpected ACL principal or rule' }
    }
    foreach ($id in $ids) {
        $matching = @($rules | Where-Object { $_.IdentityReference.Value -eq $id -and ($_.FileSystemRights -band [System.Security.AccessControl.FileSystemRights]::FullControl) -eq [System.Security.AccessControl.FileSystemRights]::FullControl })
        if ($matching.Count -eq 0) { throw 'required owner/system rights missing' }
    }
}
New-Item -ItemType Directory -Path $root | Out-Null
try {
    $acl = [System.Security.AccessControl.DirectorySecurity]::new()
    $acl.SetOwner($current)
    $acl.SetAccessRuleProtection($true,$false)
    $acl.AddAccessRule((Rule $current ([System.Security.AccessControl.FileSystemRights]::FullControl)))
    if ($current.Value -ne $system.Value) { $acl.AddAccessRule((Rule $system ([System.Security.AccessControl.FileSystemRights]::FullControl))) }
    Set-Acl -LiteralPath $root -AclObject $acl
    Assert-PrivateAcl $root $true
    $child = Join-Path $root 'receipt.json'
    Set-Content -LiteralPath $child -Value '{}' -NoNewline
    Assert-PrivateAcl $child $false
    $tampered = Get-Acl -LiteralPath $root
    $tampered.AddAccessRule((Rule $everyone ([System.Security.AccessControl.FileSystemRights]::ReadAndExecute)))
    Set-Acl -LiteralPath $root -AclObject $tampered
    $rejected = $false
    try { Assert-PrivateAcl $root $true } catch { if ($_.Exception.Message -ne 'unexpected ACL principal or rule') { throw }; $rejected = $true }
    if (-not $rejected) { throw 'unexpected Everyone rule accepted' }
    Set-Acl -LiteralPath $root -AclObject $acl
    Assert-PrivateAcl $root $true
    Write-Output 'PASS: protected private root DACL, child inheritance, unauthorized principal rejected'
} finally { Remove-Item -LiteralPath $root -Recurse -Force }
