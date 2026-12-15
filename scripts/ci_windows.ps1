# Teste de ponta a ponta no Windows (GitHub Actions): instala em modo silencioso, confere tudo e desinstala.
$ErrorActionPreference = 'Stop'
function Falha($m) { Write-Host "FALHOU: $m"; exit 1 }
$setup = Get-ChildItem saida\AzevedoColetorXML-Setup-*.exe | Select-Object -First 1
if (-not $setup) { Falha 'instalador não encontrado' }
$inst = 'C:\Program Files\AzevedoColetor'
$dados = 'C:\ProgramData\AzevedoColetor'
$emails = 'C:\ci_emails'

python scripts\gerar_xml_teste.py 'C:\AAA_Emissor\XML\2026\11' 3
@"
[coletor]
nome=Empresa Teste CI
cnpjs=11.222.333/0001-81
remetente=coletor@exemplo.com
senha=abcd efgh ijkl mnop
destino=captura@exemplo.com
aviso=avisos@exemplo.com
desde=01/01/2020
"@ | Set-Content -Encoding Unicode (Join-Path $setup.DirectoryName 'coletor.ini')

$env:AZCOL_SMTP_PASTA = $emails
$p = Start-Process $setup.FullName -ArgumentList '/S' -Wait -PassThru
if ($p.ExitCode -ne 0) { Falha "instalador saiu com código $($p.ExitCode)" }
Write-Host 'instalado'

foreach ($f in "$inst\python\pythonw.exe", "$inst\iniciar.py", "$inst\app\coletor\__main__.py", "$dados\dados\config.json", "$dados\dados\senha.bin", "$inst\desinstalar.exe") {
  if (-not (Test-Path $f)) { Falha "faltou $f" }
}
$senha = [IO.File]::ReadAllBytes("$dados\dados\senha.bin")
if ([Text.Encoding]::ASCII.GetString($senha) -match 'abcd') { Falha 'senha gravada sem cifrar' }
$cfg = Get-Content "$dados\dados\config.json" -Raw | ConvertFrom-Json
if ($cfg.cnpjs[0] -ne '11222333000181') { Falha "CNPJ errado na configuração: $($cfg.cnpjs)" }
$acl = (icacls $dados) -join "`n"
Write-Host $acl
if ($acl -match 'BUILTIN\\Users' -or $acl -match '\\Usuários') { Falha 'pasta de dados acessível a usuários comuns' }
$xmlTarefa = (schtasks /Query /TN "Azevedo Coletor de XML" /XML) -join "`n"
if ($xmlTarefa -notmatch 'S-1-5-18' -or $xmlTarefa -notmatch 'PT1H') { Falha 'tarefa agendada errada' }
if (-not (Get-ChildItem $emails -Filter *.eml | Where-Object { (Get-Content $_.FullName -Raw) -match 'instalado' })) { Falha 'sem e-mail de teste' }
Write-Host 'configuração, senha cifrada, ACL e tarefa: ok'

# a primeira rodada (SYSTEM) começou pelo instalador; para e roda direto, só no disco de teste
Start-Sleep -Seconds 20
schtasks /End /TN "Azevedo Coletor de XML" | Out-Null
$info = (schtasks /Query /TN "Azevedo Coletor de XML" /V /FO LIST) -join "`n"
Write-Host $info
if (Test-Path "$dados\dados\iniciar.log") { Get-Content "$dados\dados\iniciar.log"; Falha 'o lançador registrou erro na rodada da tarefa' }
Start-Sleep -Seconds 5
$env:AZCOL_DISCOS = 'C:\AAA_Emissor'
Remove-Item -Force "$dados\dados\estado.db*" -ErrorAction SilentlyContinue
& "$inst\python\python.exe" -I "$inst\iniciar.py" --rodar
if ($LASTEXITCODE -ne 0) { Falha "rodada saiu com $LASTEXITCODE" }
Get-Content "$dados\dados\coletor.log" -Tail 20
$lote = Get-ChildItem $emails -Filter *.eml | Where-Object { (Get-Content $_.FullName -Raw) -match '\| lote ' }
if (-not $lote) { Falha 'nenhum lote de XML enviado' }
if (-not (Get-ChildItem $emails -Filter *.eml | Where-Object { (Get-Content $_.FullName -Raw) -match 'sinal de vida' })) { Falha 'sem sinal de vida' }
$html = Get-Content "$dados\situacao\situacao.html" -Raw
if ($html -notmatch [regex]::Escape('C:\AAA_Emissor\XML')) { Falha 'a pasta do emissor não foi achada' }
Write-Host 'rodada completa: ok'

# segunda rodada não reenvia
$antes = (Get-ChildItem $emails).Count
& "$inst\python\python.exe" -I "$inst\iniciar.py" --rodar
if ((Get-ChildItem $emails).Count -ne $antes) { Falha 'reenviou na segunda rodada' }

# desinstalação
Start-Process "$inst\desinstalar.exe" -ArgumentList '/S', "_?=$inst" -Wait
schtasks /Query /TN "Azevedo Coletor de XML" 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) { Falha 'tarefa ficou depois de desinstalar' }
if (Test-Path $dados) { Falha 'dados ficaram depois de desinstalar' }
Write-Host 'TUDO OK'
exit 0
