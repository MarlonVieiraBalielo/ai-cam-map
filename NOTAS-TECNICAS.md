# Notas técnicas

## Decisões

- OpenCV captura webcam, arquivo ou RTSP. Em uso normal, o YOLOv8n roda em CPU com ByteTrack. O vídeo sintético usa o `BlobDetector`, que identifica as figuras magenta sem carregar o YOLO.
- As zonas usam coordenadas normalizadas para sobreviver a mudanças de resolução. O ponto de referência é o centro da base da caixa da pessoa e a borda conta como parte da zona.
- O tempo de espera começa na primeira detecção contínua, antes da confirmação da ocupação. Se a mesa esvaziar antes do atendimento, o SQLite registra a saída com `atendida_em` em branco.
- Amarelo e vermelho disparam uma vez por ocupação. Repetição do vermelho e revisita são opcionais, com valor padrão 0. Ao registrar a revisita, o cronômetro reinicia.
- A simulação passa pelo mesmo filtro de presença da câmera. Os botões de avanço deslocam os marcadores de tempo. Sem câmera, o painel mostra “SEM CAMERA” e a simulação segue disponível. A busca de webcam tenta o índice configurado e depois 0, 1 e 2, com DirectShow no Windows.
- Os frames ficam em memória e o vídeo anotado sai em MJPEG por `/video`. O acesso usa PIN e cookie assinado. A integração com o app da equipe parte do computador da câmera. O Telegram envia só texto em uma thread separada.

## Limitações

- A instalação é para rede interna, com HTTP. A tela do garçom recebe avisos por WebSocket enquanto está aberta. O manifesto atual não inclui service worker. Quem abre a tela depois vê o estado da mesa, sem replay dos alertas.
- Pessoas em pé também contam como presença se permanecerem tempo suficiente na zona. Oclusão e câmera baixa prejudicam a detecção. O README descreve os ajustes de posição e tempo.
- A primeira instalação baixa o PyTorch e o modelo YOLO. Use um caminho curto no Windows.

## Validação registrada

O fluxo já foi verificado com vídeo sintético, servidor ao vivo e navegador, incluindo o editor de zonas e a tela do garçom em 375 px. O YOLO foi verificado na imagem `bus.jpg` da Ultralytics. Telegram tem teste com mock. As verificações em webcam física, celular real, janela OpenCV e execução completa dos dois scripts de partida seguem pendentes.
