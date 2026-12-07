from flask import Flask, render_template, redirect, request, url_for, session, flash
from flask_mysqldb import MySQL
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import date, datetime, timedelta

app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True

app.config["MYSQL_HOST"] = "localhost"
app.config["MYSQL_USER"] = "root"
app.config["MYSQL_PASSWORD"] = "26102007ch"
app.config["MYSQL_DB"] = "psicocitas"
app.config["MYSQL_CHARSET"] = "utf8mb4"
app.secret_key = "psicocitas_clave_secreta"

mysql = MySQL(app)



def ruta_por_rol(rol):
    if rol == "Administrador":
        return url_for("admin_usuarios")
    if rol == "Médico":
        return url_for("medico_solicitudes")
    return url_for("usuario_citas")



@app.route("/")
def home():
    if "id_usuario" in session:
        return redirect(ruta_por_rol(session.get("rol")))
    return render_template("login.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if "id_usuario" in session:
        return redirect(ruta_por_rol(session.get("rol")))

    if request.method == "POST":
        correo = request.form["correo"].strip().lower()
        password = request.form["password"]

        cursor = mysql.connection.cursor()
        sql = """
            SELECT usuarios.id, usuarios.nombre, usuarios.apellido_p,
                   usuarios.password, usuarios.activo, roles.nombre
            FROM usuarios
            INNER JOIN roles ON usuarios.id_rol = roles.id_rol
            WHERE usuarios.correo = %s
        """
        cursor.execute(sql, (correo,))
        usuario = cursor.fetchone()
        cursor.close()

        if usuario and check_password_hash(usuario[3], password):
            if usuario[4] == 0:
                flash("Tu cuenta está desactivada.", "error")
                return render_template("login.html", correo=correo)

            session["id_usuario"] = usuario[0]
            session["nombre"] = f"{usuario[1]} {usuario[2]}"
            session["rol"] = usuario[5]
            return redirect(ruta_por_rol(usuario[5]))

        flash("Correo o contraseña incorrectos.", "error")
        return render_template("login.html", correo=correo)

    return render_template("login.html")

@app.route("/registro", methods=["GET", "POST"])
def registro():
    if "id_usuario" in session:
        return redirect(ruta_por_rol(session.get("rol")))

    if request.method == "POST":
        nombre = request.form["nombre"].strip()
        apellido_p = request.form["apellido_p"].strip()
        apellido_m = request.form.get("apellido_m", "").strip()
        correo = request.form["correo"].strip().lower()
        password = request.form["password"]
        telefono = request.form["telefono"].replace(" ", "").replace("-", "")
        fecha_nacimiento = request.form["fecha_nacimiento"]
        contacto_emergencia = request.form.get("contacto_emergencia", "").strip()

        con = mysql.connection.cursor()
        con.execute("SELECT id FROM usuarios WHERE correo = %s", (correo,))
        if con.fetchone():
            con.close()
            flash("El correo ya está registrado.", "error")
            return redirect(url_for("registro"))

        con.execute("SELECT id_rol FROM roles WHERE nombre = %s", ("Usuario",))
        rol = con.fetchone()
        if not rol:
            con.close()
            flash("No se encontró el rol Usuario.", "error")
            return redirect(url_for("registro"))

        password_hash = generate_password_hash(password)
        con.execute("""
            INSERT INTO usuarios
            (nombre, apellido_p, apellido_m, correo, password, telefono,
             fecha_nacimiento, contacto_emergencia, id_rol)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            nombre,
            apellido_p,
            apellido_m,
            correo,
            password_hash,
            telefono,
            fecha_nacimiento,
            contacto_emergencia or None,
            rol[0],
        ))
        mysql.connection.commit()
        con.close()

        session["correo_registrado"] = correo
        return redirect(url_for("registro_listo"))

    hoy = date.today()
    fecha_max_nacimiento = hoy.replace(year=hoy.year - 18)
    return render_template(
        "registro.html",
        datos={},
        fecha_max_nacimiento=fecha_max_nacimiento,
    )

@app.route("/registro/listo")
def registro_listo():
    correo = session.pop("correo_registrado", None)
    if correo is None:
        return redirect(url_for("login"))
    return render_template("registro_listo.html", correo=correo)

@app.route("/logout")
def logout():
    session.clear()
    flash("Cerraste sesión correctamente.", "success")
    return redirect(url_for("login"))




if __name__ == "__main__":
    app.run(port=5000)