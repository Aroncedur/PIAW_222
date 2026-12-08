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




# ---------------- Funciones de apoyo para las rutas del médico ----------------

def validar_fecha_hora(fecha_txt, hora_txt):
    """Regresa un mensaje de error, o None si la fecha y la hora son válidas."""
    try:
        fecha = datetime.strptime(fecha_txt, "%Y-%m-%d").date()
    except ValueError:
        return "La fecha no es válida."

    limites = fechas_form()
    if fecha < limites["manana"]:
        return "La nueva fecha debe ser a partir de mañana."
    if fecha > limites["fecha_max"]:
        return "La nueva fecha no puede ser a más de 90 días."
    if fecha.weekday() >= 5:
        return "Solo se atiende de lunes a viernes."
    if hora_txt not in HORARIOS:
        return "Selecciona una hora válida."
    return None


def obtener_cita_medico(con, id_cita):
    """Trae (id_estatus, fecha, hora) de una cita SOLO si es del médico en sesión."""
    con.execute("""
        SELECT id_estatus, fecha, TIME_FORMAT(hora, '%%H:%%i')
        FROM citas
        WHERE id_cita = %s AND id_medico = %s
    """, (id_cita, session["id_usuario"]))
    return con.fetchone()


def hay_empalme(con, fecha, hora, id_cita):
    """True si el médico ya tiene ocupado ese horario (cita aprobada o fecha propuesta)."""
    con.execute("""
        SELECT COUNT(*) FROM citas
        WHERE id_medico = %s AND id_cita <> %s
          AND (
                (id_estatus = %s AND fecha = %s AND hora = %s)
             OR (id_estatus = %s AND nueva_fecha = %s AND nueva_hora = %s)
          )
    """, (session["id_usuario"], id_cita,
          APROBADA, fecha, hora,
          REPROGRAMADA, fecha, hora))
    return con.fetchone()[0] > 0


@app.route("/medico/solicitudes")
def medico_solicitudes():
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Médico":
        return "Acceso denegado", 403

    con = mysql.connection.cursor()
    con.execute("""
        SELECT citas.id_cita, usuarios.id, usuarios.nombre, usuarios.apellido_p, usuarios.apellido_m,
               DATE_FORMAT(citas.fecha, '%%d/%%m/%%Y'), TIME_FORMAT(citas.hora, '%%H:%%i'),
               citas.modalidad, citas.motivo, estatus_cita.nombre, citas.id_estatus,
               citas.motivo_rechazo, DATE_FORMAT(citas.nueva_fecha, '%%d/%%m/%%Y'),
               TIME_FORMAT(citas.nueva_hora, '%%H:%%i')
        FROM citas
        INNER JOIN usuarios ON citas.id_paciente = usuarios.id
        INNER JOIN estatus_cita ON citas.id_estatus = estatus_cita.id_estatus
        WHERE citas.id_medico = %s
        ORDER BY (citas.id_estatus = %s) DESC, citas.fecha DESC, citas.hora DESC
    """, (session["id_usuario"], PENDIENTE))
    solicitudes = con.fetchall()
    con.close()

    return render_template(
        "medico_solicitudes.html",
        nombre=session["nombre"],
        solicitudes=solicitudes,
        **fechas_form(),
    )


@app.route("/medico/solicitudes/<int:id_cita>/aprobar", methods=["POST"])
def medico_aprobar(id_cita):
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Médico":
        return "Acceso denegado", 403

    con = mysql.connection.cursor()
    cita = obtener_cita_medico(con, id_cita)

    if cita is None:
        flash("La cita no existe.", "error")
    elif cita[0] != PENDIENTE:
        flash("Solo puedes aprobar solicitudes pendientes.", "error")
    elif cita[1] < date.today():
        flash("La fecha de esta solicitud ya pasó. Recházala o reprográmala.", "error")
    elif hay_empalme(con, cita[1], cita[2], id_cita):
        flash("Ya tienes una cita ocupando ese horario. Reprograma esta solicitud.", "error")
    else:
        con.execute("UPDATE citas SET id_estatus = %s WHERE id_cita = %s",
                    (APROBADA, id_cita))
        mysql.connection.commit()
        flash("La cita fue aprobada.", "success")

    con.close()
    return redirect(url_for("medico_solicitudes"))


@app.route("/medico/solicitudes/<int:id_cita>/rechazar", methods=["POST"])
def medico_rechazar(id_cita):
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Médico":
        return "Acceso denegado", 403

    motivo_rechazo = request.form.get("motivo_rechazo", "").strip()

    con = mysql.connection.cursor()
    cita = obtener_cita_medico(con, id_cita)

    if cita is None:
        flash("La cita no existe.", "error")
    elif cita[0] != PENDIENTE:
        flash("Solo puedes rechazar solicitudes pendientes.", "error")
    elif len(motivo_rechazo) < 5 or len(motivo_rechazo) > 300:
        flash("El motivo del rechazo debe tener de 5 a 300 caracteres.", "error")
    else:
        con.execute("""
            UPDATE citas SET id_estatus = %s, motivo_rechazo = %s
            WHERE id_cita = %s
        """, (RECHAZADA, motivo_rechazo, id_cita))
        mysql.connection.commit()
        flash("La solicitud fue rechazada.", "success")

    con.close()
    return redirect(url_for("medico_solicitudes"))


@app.route("/medico/solicitudes/<int:id_cita>/reprogramar", methods=["POST"])
def medico_reprogramar(id_cita):
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Médico":
        return "Acceso denegado", 403

    nueva_fecha = request.form.get("nueva_fecha", "")
    nueva_hora = request.form.get("nueva_hora", "")
    nota = request.form.get("nota", "").strip()
    destino = "medico_agenda" if request.form.get("origen") == "agenda" else "medico_solicitudes"

    con = mysql.connection.cursor()
    cita = obtener_cita_medico(con, id_cita)
    error = validar_fecha_hora(nueva_fecha, nueva_hora)

    if cita is None:
        flash("La cita no existe.", "error")
    elif cita[0] not in (PENDIENTE, APROBADA):
        flash("Solo puedes reprogramar citas pendientes o aprobadas.", "error")
    elif error:
        flash(error, "error")
    elif len(nota) > 300:
        flash("La nota no puede tener más de 300 caracteres.", "error")
    elif str(cita[1]) == nueva_fecha and cita[2] == nueva_hora:
        flash("La nueva fecha y hora son iguales a las actuales.", "error")
    elif hay_empalme(con, nueva_fecha, nueva_hora, id_cita):
        flash("Ya tienes ocupado ese horario. Elige otro.", "error")
    else:
        con.execute("""
            UPDATE citas
            SET id_estatus = %s, nueva_fecha = %s, nueva_hora = %s, nota_reprogramacion = %s
            WHERE id_cita = %s
        """, (REPROGRAMADA, nueva_fecha, nueva_hora, nota or None, id_cita))
        mysql.connection.commit()
        flash("Se propuso la nueva fecha al paciente.", "success")

    con.close()
    return redirect(url_for(destino))


@app.route("/medico/agenda")
def medico_agenda():
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Médico":
        return "Acceso denegado", 403

    con = mysql.connection.cursor()
    con.execute("""
        SELECT citas.id_cita, usuarios.id, usuarios.nombre, usuarios.apellido_p, usuarios.apellido_m,
               DATE_FORMAT(citas.fecha, '%%d/%%m/%%Y'), TIME_FORMAT(citas.hora, '%%H:%%i'),
               citas.modalidad, citas.motivo, (citas.fecha <= CURDATE())
        FROM citas
        INNER JOIN usuarios ON citas.id_paciente = usuarios.id
        WHERE citas.id_medico = %s AND citas.id_estatus = %s
        ORDER BY citas.fecha ASC, citas.hora ASC
    """, (session["id_usuario"], APROBADA))
    agenda = con.fetchall()
    con.close()

    return render_template(
        "medico_agenda.html",
        nombre=session["nombre"],
        agenda=agenda,
        **fechas_form(),
    )


@app.route("/medico/citas/<int:id_cita>/realizada", methods=["POST"])
def medico_realizada(id_cita):
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Médico":
        return "Acceso denegado", 403

    nota_sesion = request.form.get("nota_sesion", "").strip()

    con = mysql.connection.cursor()
    cita = obtener_cita_medico(con, id_cita)

    if cita is None:
        flash("La cita no existe.", "error")
    elif cita[0] != APROBADA:
        flash("Solo puedes marcar como realizadas las citas aprobadas.", "error")
    elif cita[1] > date.today():
        flash("No puedes marcar como realizada una cita que todavía no llega.", "error")
    elif len(nota_sesion) > 500:
        flash("La nota de la sesión no puede tener más de 500 caracteres.", "error")
    else:
        con.execute("""
            UPDATE citas SET id_estatus = %s, nota_sesion = %s
            WHERE id_cita = %s
        """, (REALIZADA, nota_sesion or None, id_cita))
        mysql.connection.commit()
        flash("La cita se marcó como realizada.", "success")

    con.close()
    return redirect(url_for("medico_agenda"))


@app.route("/medico/pacientes")
def medico_pacientes():
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Médico":
        return "Acceso denegado", 403

    con = mysql.connection.cursor()
    con.execute("""
        SELECT usuarios.id, usuarios.nombre, usuarios.apellido_p, usuarios.apellido_m,
               usuarios.telefono, COUNT(citas.id_cita), DATE_FORMAT(MAX(citas.fecha), '%%d/%%m/%%Y')
        FROM citas
        INNER JOIN usuarios ON citas.id_paciente = usuarios.id
        WHERE citas.id_medico = %s
        GROUP BY usuarios.id, usuarios.nombre, usuarios.apellido_p, usuarios.apellido_m, usuarios.telefono
        ORDER BY usuarios.apellido_p, usuarios.nombre
    """, (session["id_usuario"],))
    pacientes = con.fetchall()
    con.close()

    return render_template("medico_pacientes.html", nombre=session["nombre"], pacientes=pacientes)


@app.route("/medico/pacientes/<int:id_paciente>")
def medico_historial(id_paciente):
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Médico":
        return "Acceso denegado", 403

    con = mysql.connection.cursor()
    con.execute("""
        SELECT DATE_FORMAT(citas.fecha, '%%d/%%m/%%Y'), TIME_FORMAT(citas.hora, '%%H:%%i'),
               citas.modalidad, citas.motivo, estatus_cita.nombre, citas.id_estatus,
               citas.motivo_rechazo, citas.nota_sesion
        FROM citas
        INNER JOIN estatus_cita ON citas.id_estatus = estatus_cita.id_estatus
        WHERE citas.id_paciente = %s AND citas.id_medico = %s
        ORDER BY citas.fecha DESC, citas.hora DESC
    """, (id_paciente, session["id_usuario"]))
    historial = con.fetchall()

    # El médico solo puede ver los datos de pacientes que tienen citas con él
    if not historial:
        con.close()
        flash("Ese paciente no tiene citas contigo.", "error")
        return redirect(url_for("medico_pacientes"))

    con.execute("""
        SELECT nombre, apellido_p, apellido_m, correo, telefono,
               DATE_FORMAT(fecha_nacimiento, '%%d/%%m/%%Y'), contacto_emergencia
        FROM usuarios WHERE id = %s
    """, (id_paciente,))
    paciente = con.fetchone()
    con.close()

    return render_template(
        "medico_historial.html",
        nombre=session["nombre"],
        paciente=paciente,
        historial=historial,
    )


if __name__ == "__main__":
    app.run(port=5000)