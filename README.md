# Salão

O Salão usa uma câmera para identificar mesas ocupadas, medir o tempo de espera e avisar a equipe. O vídeo é processado no computador do restaurante. O app da equipe e o Telegram são opcionais.

## Instalação

Use Python 3.10 ou mais recente. No Windows, abra `iniciar.bat` com um duplo clique. No macOS ou Linux, execute `./iniciar.sh`. Na primeira execução, o programa cria o ambiente, instala as dependências e baixa o modelo YOLO (`yolov8n.pt`) se for usá-lo. O painel abre em `http://localhost:8000`.

No Windows, instale em uma pasta de caminho curto, como `C:\salao`. Caminhos longos podem causar falhas no PyTorch.

Para experimentar sem câmera, rode `iniciar.bat demo` ou `./iniciar.sh demo`. O modo de demonstração usa um vídeo sintético com três mesas.

## Acesso por PIN

Na primeira execução, o terminal mostra os PINs gerados. O do gerente dá acesso ao painel, ao vídeo, ao mapa de mesas, à simulação e ao histórico. O do garçom abre a tela de atendimento, com as mesas e o botão ATENDI.

Para trocar um PIN, edite `PIN_GERENTE` ou `PIN_GARCOM` no arquivo `.env` e reinicie. A sessão dura 30 dias. Troque `SESSAO_SEGREDO` e reinicie para encerrar todas as sessões. São permitidas até cinco tentativas por IP em um minuto.

## Mapa de mesas

No painel, abra **Mapear mesas** e clique no vídeo para marcar os cantos da zona. Use **Adicionar mesa** ou dê um duplo clique para fechar o polígono. Informe o nome e clique em **Salvar mapa**. As zonas ficam em `config/tables.json`.

Também dá para usar a janela do OpenCV com `iniciar.bat desenhar` ou `./iniciar.sh desenhar`. Clique para marcar um ponto. Enter fecha a zona e pede o nome, U desfaz um ponto, D apaga uma mesa, S salva e Q sai.

## Atendimento e demonstração

Com o preset `demo`, a mesa passa de verde (livre) para laranja (ocupada) após 3 segundos de presença. O cronômetro conta desde a chegada. A mesa fica amarela aos 20 segundos e vermelha aos 40 segundos, com alerta no celular. Ao registrar o atendimento, ela fica azul. Depois de 5 segundos sem ninguém, volta ao verde.

Para testar, sente-se dentro de uma zona ou use **Simular** no painel. Os botões **+30 s**, **+5 min** e **Zerar** permitem adiantar ou reiniciar a simulação. Registre o atendimento com **Atendi** no painel ou **ATENDI** no celular.

## Tela do garçom

Conecte o celular ao mesmo Wi-Fi do computador e abra `http://IP-DO-PC:8000/garcom`. O endereço e o QR code aparecem no terminal e no painel. Se a página não abrir, confira a liberação da porta 8000 no firewall do computador.

Toque em **Ativar alertas** para liberar o áudio e mantenha a tela aberta e acesa. Os avisos aparecem na própria tela e podem tocar som. A vibração funciona em aparelhos Android compatíveis. O iPhone não oferece `navigator.vibrate`. As notificações do navegador costumam exigir HTTPS.

## Ajustes

Em `config/settings.yaml`, escolha `preset: demo` ou `preset: restaurante`. O preset também pode ser trocado no painel. No preset `restaurante`, o amarelo entra aos 3 minutos de espera e o vermelho aos 5.

Os campos `occupy_after_s` e `free_after_s` definem os segundos contínuos de presença ou ausência para ocupar ou liberar a mesa. `revisit_after_s` agenda o aviso de revisita após o atendimento. `reminder_every_s` define o intervalo entre repetições do alerta vermelho. Use 0 para desligar a revisita ou a repetição.

Em `camera.source`, informe um índice como `0` ou `1`, um arquivo de vídeo ou uma URL `rtsp://...`. Ajuste `camera.process_fps` entre 5 e 10 conforme o computador. Para listar webcams, rode `.venv\Scripts\python.exe -m app --list-cameras` no Windows ou `.venv/bin/python -m app --list-cameras` no macOS e no Linux.

## App da equipe

A integração abre um chamado com push no celular do garçom quando uma mesa aguarda atendimento. Ao tocar em **Atendido** no app da equipe, a câmera também registra o atendimento.

1. No app da equipe, entre como gerente e abra **Configurações → Câmera → Gerar chave**.
2. Cole `INTEGRACAO_URL` e `INTEGRACAO_CHAVE` no `.env` do computador da câmera e reinicie.
3. Em **Mapear mesas**, confira o **Nº no cardápio** de cada mesa. Por padrão, o sistema usa o número do nome, como 3 para “Mesa 3”.

Confira o status da conexão no painel. Durante uma queda de conexão, o programa guarda em memória até 200 eventos recentes e volta a enviá-los quando a conexão retornar.

## Telegram

Se precisar criar o `.env`, use `.env.example` como modelo. Preencha `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` e reinicie. Deixe os campos vazios para desativar os avisos.

## Posição da câmera

Instale a câmera no alto, com visão diagonal das mesas e boa iluminação. Evite apontá-la contra janelas. Desenhe zonas sem sobreposição e cubra o chão onde ficam os pés de quem se senta. A detecção usa o centro da base da caixa da pessoa como referência. Se a passagem da equipe marcar uma mesa como ocupada, ajuste a zona ou aumente `occupy_after_s`.

## Testes

No ambiente virtual, instale as dependências de desenvolvimento e rode os testes.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Os testes de tempo usam relógio simulado. Com o servidor aberto, `python tools/validate_live.py 8000 mesa-1` verifica HTTP, vídeo, WebSocket, o alerta e a ação Atendi.

## LGPD e privacidade

O sistema processa as imagens no computador do restaurante, sem gravar ou enviar vídeo e fotos. O histórico SQLite guarda horários e tempos por mesa.

Avise clientes e funcionários com uma placa visível que explique a finalidade do monitoramento: gestão do atendimento. Restrinja o acesso ao painel e mantenha só os dados necessários. Valide o uso com o responsável pela proteção de dados.

O acesso por PIN usa HTTP na rede local. Use um Wi-Fi interno confiável, separado da rede dos clientes, e mantenha a porta 8000 fechada para a internet.
