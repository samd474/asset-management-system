# Asset Manager

Django REST API, React frontend, SQL Server, and Celery jobs that sync Entra users, Intune devices and Azure resources.

## Start it

Needs Docker with Compose v2 and about 4 GB of free memory. The SQL Server image is x86-64; on Apple silicon it runs emulated.

    ./setup.sh                                   # on Windows, run in WSL or Git Bash
    docker compose up -d --build
    docker compose exec backend python manage.py createsuperuser
    docker compose exec backend python manage.py seed_demo    # optional sample data, only into an empty database

Open <http://localhost:8080> and choose **Use a local account**. Don't load sample data into a database you plan to keep.

Run the Django tests:

    docker compose exec -e DB_ENGINE=sqlite -e LOCAL_MEMORY_CACHE=true -w /tmp backend \
      sh -c 'cp -r /app /tmp/app && cd /tmp/app && python manage.py makemigrations --check --dry-run && python manage.py test tests.test_django'

CI (`.github/workflows/ci.yml`) also runs them against real SQL Server on every push.

## Connect Microsoft

In the Entra admin center, create an **app registration** (single tenant), then:

1. **Authentication**: add a *Web* redirect URI, `<PUBLIC_URL>/auth/callback`.
2. **Certificates & secrets**: add a client secret.
3. **App roles** (for users): create roles with values `Asset.Viewer`, `Asset.Technician` and `Asset.Admin`. Then assign people under *Enterprise applications > your app > Users and groups*.
4. **API permissions**: add these Microsoft Graph *application* permissions and grant admin consent:
   - `User.Read.All`
   - `DeviceManagementManagedDevices.Read.All`
   - `DeviceManagementManagedDevices.PrivilegedOperations.All`, only if you want device actions. It allows wiping devices.
5. **Azure resources** (optional): give the app the *Reader* role on each subscription.

Put the tenant ID, client ID, secret and subscription IDs in `.env`, then run `docker compose up -d`. Syncs run every four hours, or on demand from the Sync page. Run *Entra users* first.

## Labels

The **Labels** page turns an asset tag, serial number and model number into Code 128 barcodes, which any handheld scanner reads. Type values in, or use **Print label** on an asset to fill them from its record. You can print several copies, or download each barcode as an SVG for label software.

- Barcodes print at 0.33 mm per bar, a size common scanners read. Turn off "fit to page" or scaling in the print dialog.
- Plain letters, digits, spaces and symbols work; accented letters and other non-ASCII characters don't fit in Code 128 and are flagged. The limit is 40 characters.
- Scanning a label into the Assets search box finds the asset, because search covers tags and serial numbers.

## Roles

| Role | Can |
|---|---|
| Viewer | See everything and export |
| Technician | Also edit, check out, sync, and request device actions |
| Admin | Also approve or reject retire and wipe requests |

Role changes in Entra apply at the next sign-in; sessions last eight hours.

## How sync behaves

- **Microsoft owns device facts; people own the asset record.** After creating an asset, a sync never changes its status or owner. If Intune's primary user differs, it is flagged.
- **Devices match by Intune ID, then serial.** A rebuilt machine keeps its asset. Placeholder serials are ignored.
- **Nothing is deleted.** Vanished devices are flagged. If over 30% (and at least 10) vanish at once, none are, because that usually means a lost permission.
- **Device actions are off by default** (`INTUNE_ACTIONS_ENABLED`). Retire and wipe need a different admin's approval, and commands are never retried automatically.

## Before production

- Set `PUBLIC_URL=https://...` behind a TLS proxy that sets `X-Forwarded-Proto`, then set `LOCAL_LOGIN_ENABLED=false`.
- Use Azure SQL or a licensed SQL Server; the bundled Developer edition isn't licensed for production. For an external database, set the `DB_*` values and remove the `db` and `db-init` services and the `migrate` dependency on `db-init` from `compose.yaml`.
- Set up database backups. None are included.
- Pin versions: commit a `package-lock.json` and a `pip freeze`.

## Layout

    backend/assetcore/   Microsoft clients and sync rules, no Django
    backend/inventory/   Models, API, sign-in, sync jobs
    frontend/src/        React app
