"""Máquina de estados + debounce + alertas, com tempo simulado (sem sleep)."""
from app.mesa import Estado, MesaMachine, Timing

DEMO = Timing(yellow_after_s=20, red_after_s=40, occupy_after_s=3, free_after_s=5)


def run(m, present, start, end, step=1.0):
    """Alimenta a máquina de `start` a `end` e junta os eventos."""
    evs, t = [], start
    while t <= end:
        evs += m.update(present, t)
        t += step
    return evs


def kinds(evs):
    return [e.kind for e in evs]


def novo(timing=DEMO):
    return MesaMachine("m1", "Mesa 1", timing)


def test_comeca_livre():
    m = novo()
    assert m.state == Estado.LIVRE and m.level(0) == "livre"


def test_debounce_livre_para_ocupada():
    m = novo()
    run(m, True, 0, 2)  # 2 s de presença < 3 s
    assert m.state == Estado.LIVRE
    evs = run(m, True, 3, 3)
    assert m.state == Estado.AGUARDANDO and kinds(evs) == ["seated"]


def test_presenca_curta_nao_ocupa():
    m = novo()
    run(m, True, 0, 2)
    run(m, False, 3, 3)       # interrompe: zera a contagem
    run(m, True, 4, 6)        # novos 2 s
    assert m.state == Estado.LIVRE


def test_cronometro_comeca_na_chegada():
    m = novo()
    run(m, True, 0, 10)
    assert m.state == Estado.AGUARDANDO
    assert m.elapsed(10) == 10  # conta desde o início da presença (t=0)


def test_alertas_amarelo_e_vermelho_uma_vez_cada():
    m = novo()
    evs = run(m, True, 0, 100)
    assert kinds(evs) == ["seated", "yellow", "red"]
    amarelo = [e for e in evs if e.kind == "yellow"][0]
    vermelho = [e for e in evs if e.kind == "red"][0]
    assert amarelo.now == 20 and vermelho.now == 40  # sem repetição em loop


def test_nivel_por_tempo():
    m = novo()
    run(m, True, 0, 5)
    assert m.level(5) == "ocupada"
    assert m.level(20) == "amarelo"
    assert m.level(40) == "vermelho"


def test_debounce_ocupada_para_livre():
    m = novo()
    run(m, True, 0, 10)
    run(m, False, 11, 14)     # 4 s ausente < 5 s
    assert m.state == Estado.AGUARDANDO
    run(m, True, 15, 15)      # voltou: zera a ausência
    run(m, False, 16, 20)     # 4 s de novo
    assert m.state == Estado.AGUARDANDO
    evs = run(m, False, 21, 21)
    assert m.state == Estado.LIVRE and kinds(evs) == ["left"]
    assert evs[0].attended is False


def test_atendi_muda_estado_e_para_alertas():
    m = novo()
    run(m, True, 0, 25)
    evs = m.attend(25)
    assert m.state == Estado.ATENDIDA and kinds(evs) == ["attended"]
    assert evs[0].wait_s == 25
    resto = run(m, True, 26, 200)
    assert resto == []  # atendida: sem red depois
    assert m.level(100) == "atendida"


def test_atendi_em_mesa_livre_nao_faz_nada():
    m = novo()
    assert m.attend(5) == []
    assert m.state == Estado.LIVRE


def test_ciclo_completo_e_novo_ciclo_realerta():
    m = novo()
    run(m, True, 0, 30)
    m.attend(30)
    evs = run(m, False, 31, 40)
    assert kinds(evs) == ["left"] and evs[0].attended is True
    assert m.state == Estado.LIVRE
    novo_ciclo = run(m, True, 100, 150)
    assert kinds(novo_ciclo) == ["seated", "yellow", "red"]


def test_sair_sem_atendimento_zera_alertas():
    m = novo()
    run(m, True, 0, 25)
    run(m, False, 26, 40)
    assert m.state == Estado.LIVRE and m.fired == set()


def test_lembrete_vermelho_so_se_configurado():
    t = Timing(20, 40, 3, 5, reminder_every_s=30)
    m = MesaMachine("m", "Mesa", t)
    evs = run(m, True, 0, 130)
    assert kinds(evs) == ["seated", "yellow", "red", "reminder", "reminder", "reminder"]
    assert [e.now for e in evs if e.kind == "reminder"] == [70, 100, 130]  # respeita cooldown


def test_revisita_opcional():
    t = Timing(20, 40, 3, 5, revisit_after_s=60)
    m = MesaMachine("m", "Mesa", t)
    run(m, True, 0, 10)
    m.attend(10)
    evs = run(m, True, 11, 200)
    assert kinds(evs) == ["revisit"] and evs[0].now == 70  # 10 + 60
    assert m.level(80) == "revisit"
    again = m.attend(80)
    assert kinds(again) == ["revisited"] and m.level(81) == "atendida"


def test_revisita_desligada_por_padrao():
    m = novo()
    run(m, True, 0, 10)
    m.attend(10)
    assert run(m, True, 11, 5000, step=10) == []


def test_shift_avanca_o_tempo():
    m = novo()
    run(m, True, 0, 5)
    m.shift(60)
    evs = m.update(True, 5)
    assert kinds(evs) == ["yellow", "red"]  # saltou direto pelos dois limiares
    assert m.level(5) == "vermelho"


def test_shift_em_mesa_livre_com_presenca_ocupa():
    m = novo()
    m.update(True, 0)
    m.shift(10)
    assert kinds(m.update(True, 0)) == ["seated"]
