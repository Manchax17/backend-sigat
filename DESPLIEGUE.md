# Despliegue en Coolify

Guía operativa para publicar el backend (`backend-sigat`) y la web
(`web-frontend-sigat`) en el servidor **temis**. No contiene secretos: los valores
reales se configuran en Coolify.

## 1. Qué se despliega

| Pieza | Repositorio | Puerto | Healthcheck |
|---|---|---|---|
| API + worker | `SIGAT-UP/backend-sigat` | `8000` | `GET /api/v1/salud` |
| Web | `SIGAT-UP/web-frontend-sigat` | `80` | `GET /` |
| Base de datos | PostgreSQL + PostGIS (Coolify) | interno `5432` | `pg_isready` |

La API y el worker usan la **misma imagen**; el worker solo cambia el comando de
arranque (`python -m sigat_api.worker`). Para el alcance actual basta con la API.

## 2. Ramas y flujo de release

- `develop`: integración. El CI debe estar verde.
- `main`: lo que se despliega en producción.
- No despliegues una rama de feature directamente.

Flujo recomendado:

```bash
git fetch origin
git switch -c release/sprint2 origin/develop
# arreglos de despliegue, si faltan
git push -u origin release/sprint2
# PR release/sprint2 -> main; fusionar solo con CI verde
```

Después del merge, Coolify redespliega `main` por webhook (o con **Redeploy**).

## 3. Base de datos

### 3.1 Crear o revisar el recurso

En Coolify: **Project → Environment (production) → + New → Database → PostgreSQL**.
Usa PostGIS (`postgis/postgis:17-3.5-alpine` o la versión que ya exista) y:

- **Public Port:** desactivado. La API la alcanza por la red interna.
- **Database:** `sigat`.
- **User:** `sigat` (dueño de la base y del esquema).
- Guarda la contraseña en el gestor de secretos del equipo.

### 3.2 Extensiones (una sola vez)

La migración `0001` necesita `postgis` y `btree_gist`. Si el usuario `sigat` no
es superusuario, créalas con el superusuario del contenedor:

```bash
docker exec -it <contenedor-postgres> \
  psql -U postgres -d sigat \
  -c "CREATE EXTENSION IF NOT EXISTS postgis; CREATE EXTENSION IF NOT EXISTS btree_gist;"
```

### 3.3 Respaldos

En el recurso PostgreSQL → **Backups**:

- Activa el schedule (por ejemplo, diario).
- Define retención (por ejemplo, 7–30 días).
- Si está disponible, guarda los respaldos en S3, no solo en el mismo host.
- Prueba una restauración antes de considerar el entorno listo.

## 4. Backend en Coolify

### 4.1 Crear la aplicación

**Project → Environment (production) → + New → Application → GitHub** y elige
`SIGAT-UP/backend-sigat`.

Configuración:

| Campo | Valor |
|---|---|
| Branch | `main` |
| Build Pack | `Dockerfile` |
| Base Directory | `/` |
| Dockerfile Location | `/Dockerfile` |
| Ports Exposes | `8000` |
| Healthcheck Path | `/api/v1/salud` |
| Automatic Deployment | activado (webhook de GitHub) |

### 4.2 Variables de entorno

Marca como **runtime** (no build) las de la aplicación:

```env
SIGAT_ENTORNO=produccion
SIGAT_DEPURACION=false
SIGAT_PREFIJO_API=/api/v1
SIGAT_ZONA_HORARIA_PREDETERMINADA=America/Bogota

# Base de datos: nombre interno del servicio/contenedor de Coolify y base `sigat`.
# NO uses DATABASE_URL: la aplicación lee SIGAT_DB_URL.
SIGAT_DB_URL=postgresql+asyncpg://sigat:<CLAVE>@<host-interno-postgres>:5432/sigat
SIGAT_DB_ESQUEMA=sigat

# Secreto de firma: >= 32 caracteres. Genera uno distinto por entorno.
SIGAT_JWT_SECRETO=<SECRETO_DE_64_CARACTERES>

# Cookies y CORS (con HTTPS).
SIGAT_COOKIE_SEGURA=true
SIGAT_CORS_ORIGENES=["https://<dominio-de-la-web>"]

# Migraciones: déjalo en 0 si usas pre-deployment command (recomendado).
RUN_MIGRATIONS=0
```

Opcionales, solo si se usan esas funciones:

```env
SIGAT_S3_ENDPOINT=
SIGAT_S3_BUCKET=
SIGAT_S3_ACCESO=
SIGAT_S3_SECRETO=
SIGAT_SMTP_HOST=
SIGAT_SMTP_USUARIO=
SIGAT_SMTP_CLAVE=
SIGAT_SMTP_REMITENTE=
```

> `SIGAT_ENTORNO=produccion` hace que la aplicación **no arranque** si
> `SIGAT_JWT_SECRETO` es corto, si `SIGAT_COOKIE_SEGURA=false` o si
> `SIGAT_DEPURACION=true`. Configura primero HTTPS y luego activa producción.

### 4.3 Migraciones

La imagen **no migra por defecto**. Elige una de estas dos formas:

**A. Pre-deployment command (recomendado)**

En la aplicación → **Advanced → Pre-deployment Command**:

```bash
alembic upgrade head
```

Coolify lo ejecuta una vez por release, antes de arrancar el contenedor nuevo.
Deja `RUN_MIGRATIONS=0`.

**B. Entrypoint con `RUN_MIGRATIONS=1`**

El contenedor ejecuta `alembic upgrade head` al arrancar. Úsalo solo con **una**
instancia y sin pre-deployment command; con varias réplicas o con el worker
compitiendo por migrar puede haber carreras.

Verificación después del despliegue:

```bash
docker exec -it <contenedor-api> alembic current
# Debe mostrar 0008

docker exec -it <contenedor-postgres> \
  psql -U sigat -d sigat \
  -c "SELECT count(*) FROM pg_tables WHERE schemaname = 'sigat';"
# Debe ser > 0 (decenas de tablas, no 0)
```

### 4.4 Primer administrador

Con la base migrada y sin usuarios:

```bash
docker exec -it <contenedor-api> python -m sigat_api.cli referencias
# elige un --centro-id existente

docker exec -it <contenedor-api> python -m sigat_api.cli inicializar-admin \
  --cedula 1000000000 \
  --nombre Admin \
  --apellido SIGAT \
  --usuario admin.sigat \
  --correo admin@ejemplo.test \
  --centro-id 1 \
  --entorno-produccion
```

La contraseña se pide por teclado (mínimo 10 caracteres). Los demás usuarios se
crean desde la web.

## 5. Web en Coolify

**+ New → Application → GitHub → `SIGAT-UP/web-frontend-sigat`**.

| Campo | Valor |
|---|---|
| Branch | `main` |
| Build Pack | `Dockerfile` |
| Base Directory | `/` |
| Dockerfile Location | `/Dockerfile` |
| Ports Exposes | `80` |
| Healthcheck Path | `/` |

### 5.1 Variables

**Build variable** (se hornea en el bundle; cámbiala solo con redeploy):

```env
VITE_API_URL=/api/v1
```

**Runtime variable** (la usa nginx al arrancar):

```env
SIGAT_API_UPSTREAM=http://<host-interno-del-backend>:8000
```

`SIGAT_API_UPSTREAM` debe ser la URL interna que muestra Coolify para el backend
(por ejemplo `http://co8qv1moncb730lu4awplxgd:8000`), **sin ruta y sin barra
final**. Si falta, el contenedor de la web no arranca.

Modo alternativo con API en otro dominio y HTTPS:

```env
VITE_API_URL=https://api.<dominio>/api/v1
# SIGAT_API_UPSTREAM vacía
```

En ese caso configura `SIGAT_CORS_ORIGENES` en el backend con el origen de la web.

### 5.2 Por qué no se usa `http://...sslip.io`

El build de producción rechaza una `VITE_API_URL` HTTP que no sea local. Es una
protección deliberada: el token Bearer viaja en cada petición. Con
`VITE_API_URL=/api/v1` el navegador habla solo con la web y nginx reenvía al
backend por la red interna.

## 6. Dominios y TLS

1. Crea los registros DNS:
   - `sigat.<dominio>` → IP de temis (web).
   - `api.<dominio>` → IP de temis (API), si usas el modo B.
2. En cada aplicación → **Domains**, agrega el dominio y activa **Let's Encrypt**.
3. Desactiva cualquier redirección a `www` en **Domains/Advanced**.
4. Comprueba que ya no exista la regla Traefik `to-www` que devuelve 302.
5. Solo entonces pon `SIGAT_ENTORNO=produccion` y `SIGAT_COOKIE_SEGURA=true`.

Si la web y la API comparten dominio, el modo A (`/api/v1` + upstream) evita CORS
y evita exponer la API en un dominio público aparte.

## 7. Limpieza del servidor

- Elimina el contenedor PostGIS suelto que expone `0.0.0.0:5432`:

  ```bash
  docker ps -a --filter name=sigat
  docker rm -f <contenedor-suelto>
  ```

  Si aún lo necesitan, recréalo con `-p 127.0.0.1:5432:5432` y restringe el
  firewall; nunca lo dejes en `0.0.0.0`.
- Revisa `/etc/sudoers.d/90-coolify-sigat` y la pertenencia al grupo `docker`.
  Coolify los necesita, pero conviene documentar quién puede abrir terminal en
  temis y rotar accesos cuando cambie el equipo.

## 8. Smoke test posterior al despliegue

```bash
# API directa (si tiene dominio propio)
curl -i https://api.<dominio>/api/v1/salud

# API a través del proxy de la web (modo A)
curl -i https://sigat.<dominio>/api/v1/salud

# Web
curl -I https://sigat.<dominio>/

# Estado de migraciones y tablas
docker exec -it <contenedor-api> alembic current
docker exec -it <contenedor-postgres> psql -U sigat -d sigat \
  -c "SELECT version_num FROM api.alembic_version;"
```

Resultado esperado: `200 OK` en salud, `0008` en Alembic y tablas en el esquema
`sigat`. Luego prueba un login real desde la web.

## 9. Rollback

1. En Coolify, redeploy del commit anterior de `main`.
2. Si el problema es de esquema, **no** hagas `downgrade` a ciegas: las
   migraciones de datos no son reversibles sin revisión. Restaura el respaldo
   más reciente y vuelve a desplegar la versión que corresponda.
3. Deja constancia en `CHANGELOG.md` y en `bd/CAMBIOS.md`.

## 10. Errores típicos

| Síntoma | Causa probable | Solución |
|---|---|---|
| `COPY failed: README.md not found` | Dockerfile viejo | Actualizar a `main` con el fix del Dockerfile |
| API arranca pero 0 tablas | Nunca se ejecutó Alembic | Pre-deployment `alembic upgrade head` o `RUN_MIGRATIONS=1` |
| `alembic current` vacío | `SIGAT_DB_URL` apunta a otra base | Revisar host, puerto y base `/sigat` |
| Web no arranca | Falta `SIGAT_API_UPSTREAM` en modo A | Definir la URL interna del backend |
| Build de la web falla por `VITE_API_URL` | Se pasó una URL HTTP pública | Usar `/api/v1` + upstream, o HTTPS |
| Login no mantiene sesión | `SIGAT_COOKIE_SEGURA=true` sobre HTTP | Configurar TLS antes de activar producción |
