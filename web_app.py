"""Web dashboard for geocoding CSV files — deployable to Render."""

import os
import secrets
import tempfile
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from csv_handler import read_coordinates, write_results_xlsx
from geocode_service import geocode_coordinates, get_api_key_from_env

APP_DIR = Path(__file__).resolve().parent
IS_RENDER = os.environ.get("RENDER") == "true"
MAX_ROWS = 50 if IS_RENDER else 100

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(32))

APP_USERNAME = os.environ.get("APP_USERNAME", "admin")
APP_PASSWORD = os.environ.get("APP_PASSWORD", "changeme")
APP_PASSWORD_HASH = os.environ.get("APP_PASSWORD_HASH") or generate_password_hash(APP_PASSWORD)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("logged_in"):
        return redirect(url_for("dashboard"))

    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if username == APP_USERNAME and check_password_hash(APP_PASSWORD_HASH, password):
            session["logged_in"] = True
            session["username"] = username
            return redirect(url_for("dashboard"))
        error = "Invalid username or password."

    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def dashboard():
    return render_template(
        "dashboard.html",
        username=session.get("username", APP_USERNAME),
        is_render=IS_RENDER,
        max_rows=MAX_ROWS,
        has_api_key=bool(get_api_key_from_env()),
    )


@app.route("/process", methods=["POST"])
@login_required
def process():
    upload = request.files.get("csv_file")
    if not upload or not upload.filename:
        flash("Please choose a CSV file to upload.", "error")
        return redirect(url_for("dashboard"))

    if not upload.filename.lower().endswith(".csv"):
        flash("Only .csv files are supported.", "error")
        return redirect(url_for("dashboard"))

    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".csv") as temp_input:
            upload.save(temp_input.name)
            input_path = Path(temp_input.name)

        coordinates = list(read_coordinates(input_path))
        input_path.unlink(missing_ok=True)

        if not coordinates:
            flash("No valid coordinates found in the CSV.", "error")
            return redirect(url_for("dashboard"))

        if len(coordinates) > MAX_ROWS:
            flash(f"Maximum {MAX_ROWS} rows per upload. Your file has {len(coordinates)}.", "error")
            return redirect(url_for("dashboard"))

        use_scraping = request.form.get("use_scraping") == "on" and not IS_RENDER
        api_key = get_api_key_from_env()

        results = geocode_coordinates(
            iter(coordinates),
            api_key=api_key,
            use_scraping=use_scraping,
            delay_seconds=1.0 if use_scraping else 0.2,
        )

        output_path = Path(tempfile.mkstemp(suffix=".xlsx")[1])
        write_results_xlsx(output_path, results)
        session["download_path"] = str(output_path)
        session["download_name"] = f"{Path(upload.filename).stem}_geocoded.xlsx"
        session["row_count"] = len(results)

        flash(f"Done! Processed {len(results)} location(s). Click Download to get your Excel file.", "success")
    except Exception as exc:
        flash(f"Processing failed: {exc}", "error")

    return redirect(url_for("dashboard"))


@app.route("/download")
@login_required
def download():
    path = session.get("download_path")
    name = session.get("download_name", "geocoded_addresses.xlsx")

    if not path or not Path(path).exists():
        flash("No file ready. Process a CSV first.", "error")
        return redirect(url_for("dashboard"))

    return send_file(path, as_attachment=True, download_name=name)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=not IS_RENDER)
