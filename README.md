# Always-on Agents

## Лабораторні роботи

- [№1. Runtime, harness і workflow](labs/01/README.md) · [PDF для завантаження](labs/01/lab-01.pdf)
- [№2. Агент із Kubernetes і GitHub MCP](labs/02/README.md) · [PDF для завантаження](labs/02/lab-02.pdf)
- [№3. Віддалена пам’ять Xray та ізоляція даних](labs/03/README.md) · [PDF для завантаження](labs/03/lab-03.pdf)
- [№4. AX Studio, sandbox і планування звітів](labs/04/README.md) · [PDF для завантаження](labs/04/lab-04.pdf)
- [№5. Відновлення demo-web і таймер Temporal](labs/05/README.md) · [PDF для завантаження](labs/05/lab-05.pdf)

## GitHub Codespaces

Відкрий у GitHub гілку з [конфігурацією](.devcontainer/devcontainer.json)
і вибери **Code → Codespaces → Create codespace**. Для практичних робіт із
[abox](https://github.com/den-vasyliev/abox/tree/feat/temporal-demo)
передбачено 4 ядра й 16 ГБ пам’яті. Для читання першої роботи запускати
Codespace не потрібно.

У терміналі Codespace перевір доступність інструментів.

```bash
go version
docker info --format '{{.ServerVersion}}'
kubectl version --client
helm version --short
```

Конфігурація використовує [образ Universal](https://github.com/devcontainers/images/tree/main/src/universal).
Кластер автоматично не створюється. Після запуску сервісів відкривай їх
через вкладку **Ports** із доступом **Private**. Після роботи зупини
Codespace через **Stop codespace**.
