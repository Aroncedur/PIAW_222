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

HORARIOS = ["09:00", "10:00", "11:00", "12:00", "13:00", "16:00", "17:00", "18:00"]
MODALIDADES = ["Presencial", "En línea"]

PENDIENTE = 1
APROBADA = 2
RECHAZADA = 3
REPROGRAMADA = 4
CANCELADA = 5
REALIZADA = 6


def fechas_form():
    hoy = date.today()
    return {
        "manana": hoy + timedelta(days=1),
        "fecha_max": hoy + timedelta(days=90),
        "horarios": HORARIOS,
        "modalidades": MODALIDADES,
    }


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


@app.route("/usuario/citas")
def usuario_citas():
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Usuario":
        return "Acceso denegado", 403

    con = mysql.connection.cursor()
    con.execute("""
        SELECT usuarios.id, usuarios.nombre, usuarios.apellido_p, usuarios.apellido_m
        FROM usuarios
        INNER JOIN roles ON usuarios.id_rol = roles.id_rol
        WHERE roles.nombre = 'Médico' AND usuarios.activo = 1
        ORDER BY usuarios.apellido_p
    """)
    medicos = con.fetchall()

    con.execute("""
        SELECT citas.id_cita, usuarios.nombre, usuarios.apellido_p, usuarios.apellido_m,
               DATE_FORMAT(citas.fecha, '%%d/%%m/%%Y'), TIME_FORMAT(citas.hora, '%%H:%%i'),
               citas.modalidad, citas.motivo, estatus_cita.nombre, citas.id_estatus,
               citas.motivo_rechazo, DATE_FORMAT(citas.nueva_fecha, '%%d/%%m/%%Y'),
               TIME_FORMAT(citas.nueva_hora, '%%H:%%i'), citas.nota_reprogramacion
        FROM citas
        INNER JOIN usuarios ON citas.id_medico = usuarios.id
        INNER JOIN estatus_cita ON citas.id_estatus = estatus_cita.id_estatus
        WHERE citas.id_paciente = %s
        ORDER BY citas.fecha DESC, citas.hora DESC
    """, (session["id_usuario"],))
    citas = con.fetchall()
    con.close()

    return render_template(
        "usuario_citas.html",
        nombre=session["nombre"],
        medicos=medicos,
        citas=citas,
        **fechas_form(),
    )


@app.route("/usuario/citas/solicitar", methods=["POST"])
def usuario_solicitar():
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Usuario":
        return "Acceso denegado", 403

    id_medico = request.form["id_medico"]
    fecha = request.form["fecha"]
    hora = request.form["hora"]
    modalidad = request.form["modalidad"]
    motivo = request.form["motivo"].strip()

    con = mysql.connection.cursor()
    con.execute("""
        SELECT COUNT(*) FROM citas
        WHERE id_medico = %s AND fecha = %s AND hora = %s AND id_estatus = %s
    """, (id_medico, fecha, hora, APROBADA))
    empalme = con.fetchone()[0] > 0

    if empalme:
        flash("El psicólogo ya tiene una cita aprobada en ese horario.", "error")
    else:
        con.execute("""
            INSERT INTO citas (id_paciente, id_medico, fecha, hora, modalidad, motivo, id_estatus)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (session["id_usuario"], id_medico, fecha, hora, modalidad, motivo, PENDIENTE))
        mysql.connection.commit()
        flash("Tu solicitud de cita fue enviada.", "success")

    con.close()
    return redirect(url_for("usuario_citas"))


@app.route("/usuario/citas/<int:id_cita>/cancelar", methods=["POST"])
def usuario_cancelar(id_cita):
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Usuario":
        return "Acceso denegado", 403

    con = mysql.connection.cursor()
    con.execute("""
        UPDATE citas SET id_estatus = %s
        WHERE id_cita = %s AND id_paciente = %s
    """, (CANCELADA, id_cita, session["id_usuario"]))
    mysql.connection.commit()
    con.close()

    flash("La cita fue cancelada.", "success")
    return redirect(url_for("usuario_citas"))


@app.route("/usuario/citas/<int:id_cita>/aceptar", methods=["POST"])
def usuario_aceptar(id_cita):
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Usuario":
        return "Acceso denegado", 403

    con = mysql.connection.cursor()
    con.execute("""
        UPDATE citas
        SET fecha = nueva_fecha, hora = nueva_hora, id_estatus = %s,
            nueva_fecha = NULL, nueva_hora = NULL
        WHERE id_cita = %s AND id_paciente = %s AND id_estatus = %s
    """, (APROBADA, id_cita, session["id_usuario"], REPROGRAMADA))
    mysql.connection.commit()
    con.close()

    flash("Aceptaste la nueva fecha.", "success")
    return redirect(url_for("usuario_citas"))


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
    con.execute("""
        UPDATE citas SET id_estatus = %s
        WHERE id_cita = %s AND id_medico = %s
    """, (APROBADA, id_cita, session["id_usuario"]))
    mysql.connection.commit()
    con.close()

    flash("La cita fue aprobada.", "success")
    return redirect(url_for("medico_solicitudes"))


@app.route("/medico/solicitudes/<int:id_cita>/rechazar", methods=["POST"])
def medico_rechazar(id_cita):
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Médico":
        return "Acceso denegado", 403

    motivo_rechazo = request.form["motivo_rechazo"].strip()

    con = mysql.connection.cursor()
    con.execute("""
        UPDATE citas SET id_estatus = %s, motivo_rechazo = %s
        WHERE id_cita = %s AND id_medico = %s
    """, (RECHAZADA, motivo_rechazo, id_cita, session["id_usuario"]))
    mysql.connection.commit()
    con.close()

    flash("La solicitud fue rechazada.", "success")
    return redirect(url_for("medico_solicitudes"))


@app.route("/medico/solicitudes/<int:id_cita>/reprogramar", methods=["POST"])
def medico_reprogramar(id_cita):
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Médico":
        return "Acceso denegado", 403

    nueva_fecha = request.form["nueva_fecha"]
    nueva_hora = request.form["nueva_hora"]
    nota = request.form.get("nota", "").strip()
    destino = "medico_agenda" if request.form.get("origen") == "agenda" else "medico_solicitudes"

    con = mysql.connection.cursor()
    con.execute("""
        UPDATE citas
        SET id_estatus = %s, nueva_fecha = %s, nueva_hora = %s, nota_reprogramacion = %s
        WHERE id_cita = %s AND id_medico = %s
    """, (REPROGRAMADA, nueva_fecha, nueva_hora, nota or None, id_cita, session["id_usuario"]))
    mysql.connection.commit()
    con.close()

    flash("Se propuso la nueva fecha al paciente.", "success")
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
    con.execute("""
        UPDATE citas SET id_estatus = %s, nota_sesion = %s
        WHERE id_cita = %s AND id_medico = %s
    """, (REALIZADA, nota_sesion or None, id_cita, session["id_usuario"]))
    mysql.connection.commit()
    con.close()

    flash("La cita se marcó como realizada.", "success")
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
        SELECT nombre, apellido_p, apellido_m, correo, telefono,
               DATE_FORMAT(fecha_nacimiento, '%%d/%%m/%%Y'), contacto_emergencia
        FROM usuarios WHERE id = %s
    """, (id_paciente,))
    paciente = con.fetchone()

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
    con.close()

    return render_template(
        "medico_historial.html",
        nombre=session["nombre"],
        paciente=paciente,
        historial=historial,
    )


@app.route("/admin/usuarios")
def admin_usuarios():
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Administrador":
        return "Acceso denegado", 403

    filtro = request.args.get("rol", "")
    con = mysql.connection.cursor()
    con.execute("SELECT id_rol, nombre FROM roles ORDER BY id_rol")
    roles = con.fetchall()

    consulta = """
        SELECT usuarios.id, usuarios.nombre, usuarios.apellido_p, usuarios.apellido_m,
               usuarios.correo, roles.nombre, usuarios.activo, usuarios.id_rol
        FROM usuarios
        INNER JOIN roles ON usuarios.id_rol = roles.id_rol
    """
    if filtro.isdigit():
        con.execute(consulta + " WHERE usuarios.id_rol = %s ORDER BY usuarios.id", (filtro,))
    else:
        filtro = ""
        con.execute(consulta + " ORDER BY usuarios.id")
    usuarios = con.fetchall()

    con.execute("SELECT COUNT(*) FROM usuarios")
    total_usuarios = con.fetchone()[0]
    con.execute("SELECT COUNT(*) FROM citas")
    total_citas = con.fetchone()[0]
    con.execute("SELECT COUNT(*) FROM citas WHERE id_estatus = %s", (PENDIENTE,))
    total_pendientes = con.fetchone()[0]
    con.close()

    return render_template(
        "admin_usuarios.html",
        nombre=session["nombre"],
        usuarios=usuarios,
        roles=roles,
        filtro=filtro,
        total_usuarios=total_usuarios,
        total_citas=total_citas,
        total_pendientes=total_pendientes,
    )


@app.route("/admin/usuarios/guardar", methods=["POST"])
def admin_guardar():
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Administrador":
        return "Acceso denegado", 403

    id_usuario = request.form.get("id_usuario", "")
    nombre = request.form["nombre"].strip()
    apellido_p = request.form["apellido_p"].strip()
    apellido_m = request.form.get("apellido_m", "").strip()
    correo = request.form["correo"].strip().lower()
    id_rol = request.form["id_rol"]
    activo = request.form["activo"]
    password = request.form.get("password", "")

    con = mysql.connection.cursor()
    if id_usuario == "":
        con.execute("""
            INSERT INTO usuarios (nombre, apellido_p, apellido_m, correo, password, id_rol, activo)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (nombre, apellido_p, apellido_m, correo, generate_password_hash(password), id_rol, activo))
        mysql.connection.commit()
        flash("El usuario fue registrado correctamente.", "success")
    else:
        con.execute("""
            UPDATE usuarios
            SET nombre = %s, apellido_p = %s, apellido_m = %s, correo = %s, id_rol = %s, activo = %s
            WHERE id = %s
        """, (nombre, apellido_p, apellido_m, correo, id_rol, activo, id_usuario))
        if password != "":
            con.execute(
                "UPDATE usuarios SET password = %s WHERE id = %s",
                (generate_password_hash(password), id_usuario),
            )
        mysql.connection.commit()
        flash("Los datos del usuario fueron actualizados.", "success")
    con.close()

    return redirect(url_for("admin_usuarios"))


@app.route("/admin/usuarios/<int:id_usuario>/estado", methods=["POST"])
def admin_estado(id_usuario):
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session.get("rol") != "Administrador":
        return "Acceso denegado", 403

    con = mysql.connection.cursor()
    con.execute("SELECT activo FROM usuarios WHERE id = %s", (id_usuario,))
    usuario = con.fetchone()
    if usuario:
        nuevo_estado = 0 if usuario[0] == 1 else 1
        con.execute("UPDATE usuarios SET activo = %s WHERE id = %s", (nuevo_estado, id_usuario))
        mysql.connection.commit()
        flash("El estado de la cuenta fue actualizado.", "success")
    con.close()

    return redirect(url_for("admin_usuarios"))


@app.route("/perfil", methods=["GET", "POST"])
def perfil():
    if "id_usuario" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        nombre = request.form["nombre"].strip()
        apellido_p = request.form["apellido_p"].strip()
        apellido_m = request.form.get("apellido_m", "").strip()
        correo = request.form["correo"].strip().lower()
        telefono = request.form.get("telefono", "").replace(" ", "").replace("-", "")
        contacto = request.form.get("contacto_emergencia", "").strip()
        password_nueva = request.form.get("password_nueva", "")

        con = mysql.connection.cursor()
        con.execute("""
            UPDATE usuarios
            SET nombre = %s, apellido_p = %s, apellido_m = %s, correo = %s,
                telefono = %s, contacto_emergencia = %s
            WHERE id = %s
        """, (nombre, apellido_p, apellido_m, correo, telefono or None, contacto or None, session["id_usuario"]))

        if password_nueva != "":
            con.execute(
                "UPDATE usuarios SET password = %s WHERE id = %s",
                (generate_password_hash(password_nueva), session["id_usuario"]),
            )
        mysql.connection.commit()
        con.close()

        session["nombre"] = f"{nombre} {apellido_p}"
        flash("Tus datos fueron actualizados correctamente.", "success")
        return redirect(url_for("perfil"))

    con = mysql.connection.cursor()
    con.execute("""
        SELECT nombre, apellido_p, apellido_m, correo, telefono, contacto_emergencia
        FROM usuarios WHERE id = %s
    """, (session["id_usuario"],))
    fila = con.fetchone()
    con.close()

    datos = {
        "nombre": fila[0],
        "apellido_p": fila[1],
        "apellido_m": fila[2],
        "correo": fila[3],
        "telefono": fila[4] or "",
        "contacto_emergencia": fila[5] or "",
    }
    return render_template("perfil.html", nombre=session["nombre"], datos=datos)


if __name__ == "__main__":
    app.run(port=5000)