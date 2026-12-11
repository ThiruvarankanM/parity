import json
import sys
from datetime import UTC, datetime

from django.conf import settings
from django.core.management import execute_from_command_line
from django.db import connection
from django.http import HttpResponse, JsonResponse
from django.urls import path
from django.views.decorators.csrf import csrf_exempt

settings.configure(
    DEBUG=False,
    ALLOWED_HOSTS=["*"],
    ROOT_URLCONF=__name__,
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": sys.argv[2]}},
)

FIELDS = "id, title, done, created_at"


def as_dict(row):
    return {"id": row[0], "title": row[1], "done": bool(row[2]), "created_at": row[3]}


def fetch(todo_id):
    with connection.cursor() as cur:
        cur.execute(f"SELECT {FIELDS} FROM todos WHERE id = %s", [todo_id])
        row = cur.fetchone()
    return as_dict(row) if row else None


def parse(request):
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


@csrf_exempt
def todos(request):
    if request.method == "GET":
        sql, args = f"SELECT {FIELDS} FROM todos", []
        if request.GET.get("done") in ("true", "false"):
            sql, args = sql + " WHERE done = %s", [request.GET["done"] == "true"]
        with connection.cursor() as cur:
            cur.execute(sql + " ORDER BY id", args)
            return JsonResponse([as_dict(r) for r in cur.fetchall()], safe=False)
    if request.method == "POST":
        data = parse(request)
        if data is None:
            return JsonResponse({"error": "invalid JSON"}, status=400)
        title = str(data.get("title", "")).strip()
        if not title:
            return JsonResponse({"error": "title is required"}, status=400)
        with connection.cursor() as cur:
            cur.execute("INSERT INTO todos (title, done, created_at) VALUES (%s, %s, %s)",
                        [title, bool(data.get("done")), datetime.now(UTC).isoformat()])
            todo_id = cur.lastrowid
        return JsonResponse(fetch(todo_id), status=201)
    return JsonResponse({"error": "method not allowed"}, status=405)


@csrf_exempt
def todo(request, todo_id):
    item = fetch(todo_id)
    if item is None:
        return JsonResponse({"error": "not found"}, status=404)
    if request.method == "GET":
        return JsonResponse(item)
    if request.method == "PATCH":
        data = parse(request)
        if data is None:
            return JsonResponse({"error": "invalid JSON"}, status=400)
        if "title" in data:
            item["title"] = str(data["title"]).strip()
            if not item["title"]:
                return JsonResponse({"error": "title is required"}, status=400)
        if "done" in data:
            item["done"] = bool(data["done"])
        with connection.cursor() as cur:
            cur.execute("UPDATE todos SET title = %s, done = %s WHERE id = %s",
                        [item["title"], item["done"], todo_id])
        return JsonResponse(item)
    if request.method == "DELETE":
        with connection.cursor() as cur:
            cur.execute("DELETE FROM todos WHERE id = %s", [todo_id])
        return HttpResponse(status=204)
    return JsonResponse({"error": "method not allowed"}, status=405)


urlpatterns = [path("api/todos/", todos), path("api/todos/<int:todo_id>/", todo)]

if __name__ == "__main__":
    execute_from_command_line(["app.py", "runserver", f"127.0.0.1:{sys.argv[1]}", "--noreload"])
