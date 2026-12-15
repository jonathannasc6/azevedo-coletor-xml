"""Tarefa agendada do Windows que roda o coletor de hora em hora como SYSTEM (funciona sem ninguém logado,
inclusive em notebook na bateria, e recupera a rodada perdida quando o computador volta a ligar)."""
from __future__ import annotations

import os
import subprocess
import tempfile
import time
from xml.sax.saxutils import escape

NOME = "Azevedo Coletor de XML"


def xml_tarefa(pasta_instalacao: str, agora: float | None = None) -> str:
    inicio = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime((agora or time.time()) + 120))
    pythonw = os.path.join(pasta_instalacao, "python", "pythonw.exe")
    iniciar = os.path.join(pasta_instalacao, "iniciar.py")
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.3" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Envia ao escritório os XML de venda autorizados (Azevedo Contabilidade).</Description></RegistrationInfo>
  <Triggers>
    <TimeTrigger><StartBoundary>{inicio}</StartBoundary><Enabled>true</Enabled>
      <Repetition><Interval>PT1H</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
    </TimeTrigger>
    <BootTrigger><Delay>PT10M</Delay><Enabled>true</Enabled></BootTrigger>
  </Triggers>
  <Principals><Principal id="Author"><UserId>S-1-5-18</UserId><RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
    <Priority>7</Priority>
    <RestartOnFailure><Interval>PT15M</Interval><Count>3</Count></RestartOnFailure>
  </Settings>
  <Actions Context="Author">
    <Exec><Command>{escape(pythonw)}</Command><Arguments>-I "{escape(iniciar)}" --rodar</Arguments>
      <WorkingDirectory>{escape(pasta_instalacao)}</WorkingDirectory></Exec>
  </Actions>
</Task>
"""


def instalar(pasta_instalacao: str) -> None:
    fd, caminho = tempfile.mkstemp(suffix=".xml")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(xml_tarefa(pasta_instalacao).encode("utf-16"))
        r = subprocess.run(["schtasks", "/Create", "/TN", NOME, "/XML", caminho, "/F"],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise RuntimeError("não foi possível criar a tarefa agendada: " + (r.stderr or r.stdout).strip())
    finally:
        try:
            os.remove(caminho)
        except OSError:
            pass


def rodar_agora() -> None:
    subprocess.run(["schtasks", "/Run", "/TN", NOME], capture_output=True, timeout=60)


def remover() -> None:
    subprocess.run(["schtasks", "/Delete", "/TN", NOME, "/F"], capture_output=True, timeout=60)
