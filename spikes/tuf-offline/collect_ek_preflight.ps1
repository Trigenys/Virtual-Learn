# Read-only hardware inventory; optional export of manufacturer leaf only.
param([string]$PublicCertificatePath)
$ErrorActionPreference = 'Stop'
$tpm = Get-Tpm
$ek = Get-TpmEndorsementKeyInfo -HashAlgorithm sha256
if (-not $tpm.TpmPresent -or -not $tpm.TpmReady -or -not $ek.IsPresent) { throw 'TPM/EK not ready' }
$certs = @($ek.ManufacturerCertificates)
if ($certs.Count -ne 1) { throw 'One manufacturer leaf required for this pilot' }
$cert = $certs[0]
if ($PublicCertificatePath) {
    if (Test-Path -LiteralPath $PublicCertificatePath) { throw 'Refusing to overwrite certificate export' }
    [IO.File]::WriteAllBytes($PublicCertificatePath, $cert.RawData)
}
[PSCustomObject]@{
    TpmReady = $tpm.TpmReady
    Manufacturer = $tpm.ManufacturerIdTxt
    ManufacturerVersion = $tpm.ManufacturerVersionFull20
    LockedOut = $tpm.LockedOut
    EKIssuer = $cert.Issuer
    EKAlgorithm = $cert.PublicKey.Oid.Value
    EKNotAfter = $cert.NotAfter.ToUniversalTime().ToString('o')
    EKManufacturerCertificates = $certs.Count
    Scope = 'READ_ONLY_NOT_ENROLLED'
} | ConvertTo-Json -Compress
