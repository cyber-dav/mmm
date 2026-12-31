# Instalar la versión en línea

Pensado para que lo siga una persona con experiencia en servidores, o Claude con acceso a uno. Tarda alrededor de una hora. Nada de esto está publicado: se ha probado con estos mismos archivos en una máquina de pruebas, sin dirección pública ni certificado real.

## Qué hace falta

- Un servidor Linux de 64 bits con Docker. Mínimo: 2 procesadores y 4 GB de memoria. Con 4 procesadores el cálculo tarda alrededor de la mitad. Un cálculo con cuatro canales y tres años ha usado 0,8 GB.
- Un nombre, por ejemplo `mmm.miagencia.com`, que apunte a la dirección del servidor.
- Los puertos 80 y 443 abiertos, y ningún otro salvo el de administración.
- El disco del servidor cifrado, si el proveedor lo ofrece: las claves de las plataformas se guardan en él.

## Pasos

1. Copia el proyecto al servidor y entra en `server`.
2. Copia `.env.example` como `.env` y escribe el nombre del servidor.
3. Prepara el programa: `docker compose build`
4. Crea tu usuario. La contraseña se enseña una sola vez: `docker compose run --rm app mmm users add ana@miagencia.com`
5. Ábrelo: `docker compose up -d`
6. Entra en `https://mmm.miagencia.com`. El certificado se pide solo y tarda un minuto.

## Usuarios

| Para | Orden, siempre después de `docker compose run --rm app mmm users` |
|---|---|
| Alguien del equipo, que puede cambiarlo todo | `add NOMBRE` |
| Un cliente, que solo ve lo suyo | `add NOMBRE --reader --client NOMBRE-DEL-CLIENTE` |
| Ver quién puede entrar | `list` |
| Contraseña perdida | `password NOMBRE` |
| Quitar el acceso al momento | `remove NOMBRE` |

Cada persona cambia su contraseña en `/clave`. La sesión se cierra sola tras 12 horas sin usarla.

## Copias de seguridad

Todo está en el volumen `mmm_datos`: datos, análisis, usuarios y claves. Guarda la copia cifrada y fuera del servidor.

```bash
docker run --rm -v mmm_datos:/datos:ro -v "$PWD":/copia caddy:2 tar czf /copia/mmm-datos.tgz -C /datos .
```

Conviene ensayar una vez cómo se recupera antes de depender de ella.

## Actualizar el programa

`git pull && docker compose build && docker compose up -d`. Los datos no se tocan. Si hay un cálculo en marcha, se interrumpe y hay que lanzarlo otra vez.

## Conexiones con las plataformas

La dirección de vuelta que hay que dar de alta en Shopify y en Google es `https://mmm.miagencia.com/connect/return`. Los datos se descargan al arrancar y cada 24 horas. No se calcula nada sin que alguien lo pida.

## Qué no tiene

- Segundo paso al entrar, como un código en el móvil. Si hace falta, se puede poner delante Cloudflare Access o una VPN.
- Más de un cálculo a la vez.
