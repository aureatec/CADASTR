# Sistema de condomínios — fase 1

Painel web para cadastrar **condomínios**, **pessoas** e **equipamentos**. É a base que as próximas fases vão usar
(facial Hikvision, LPR, tags Control iD, app do morador).

## O que já faz

- **Condomínios** residenciais ou comerciais, com unidades ou salas criadas em lote (ex.: `101-104, 201-204`).
- **Pessoas**: proprietário, morador, inquilino, ocupante de sala, funcionário, prestador e visitante.
  - O CPF é o primeiro campo. O sistema confere os dígitos e, se a pessoa já estiver cadastrada em outro condomínio, preenche os dados.
  - Foto do rosto obrigatória para todos. Funcionário e prestador também precisam da foto do crachá.
  - A foto pode vir de um arquivo, da câmera do celular ou da webcam da portaria. Fica guardada em JPEG de até 800 px, o tamanho que os leitores faciais aceitam.
  - Visitante precisa de data de validade. Registro de consentimento (LGPD) no cadastro.
  - Veículos com placa (antiga ou Mercosul), marca, modelo, cor, ano e número da tag.
- **Equipamentos**: leitor facial, câmera LPR, antena de tag, controladora, gravador e câmera, com IP, porta, usuário, senha e sentido.
  Tem um botão **Testar** que confere se o equipamento responde na rede.
- **Usuários e perfis**:

| Perfil | O que pode |
| --- | --- |
| Administrador | Tudo, inclusive equipamentos e usuários |
| Gerente / síndico | Condomínios, unidades e pessoas. Vê os equipamentos |
| Portaria | Só pessoas |

## Como rodar no Windows

1. Instale o Python (marque "Add Python to PATH").
2. Baixe esta pasta `sistema`.
3. Dê dois cliques em `iniciar.bat`.
4. Abra no navegador: http://localhost:8000
5. No primeiro acesso, crie o usuário administrador.

Os dados ficam na pasta `dados` (banco e fotos), que **não** vai para o GitHub. Faça cópia de segurança dela.

## Para desenvolver

```
pip install -r requirements.txt pytest httpx
python -m pytest tests
python -m uvicorn app.main:app --reload
```

- `app/db.py`: tabelas.
- `app/main.py`: páginas e regras.
- `app/util.py`: CPF, placa, senhas e fotos.
- `app/templates/`: telas.
- `app/static/`: estilo e scripts.

Na nuvem, use as variáveis `DATABASE_URL` (PostgreSQL), `SEGREDO` (chave das sessões), `PASTA_DADOS` e `HTTPS=1`.

## Próximos passos

- Agente local no condomínio e envio de pessoas e fotos aos leitores faciais Hikvision.
- Leitura de tags Control iD e de placas (LPR).
- Convite de visitante por link, com autocadastro.
- Hospedagem na nuvem, com cópia de segurança automática.
- Antes de usar com dados reais: senhas dos equipamentos criptografadas e proteção contra formulários falsos (CSRF).
