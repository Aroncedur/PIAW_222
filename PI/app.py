from flask import Flask, render_template, redirect, request, url_for, session, flash, abort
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
PENDIENTE, APROBADA, RECHAZADA, REPROGRAMADA, CANCELADA, REALIZADA = 1, 2, 3, 4, 5, 6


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


def requiere_sesion(rol=None):
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if rol and session.get("rol") != rol:
        return "Acceso denegado", 403
    return None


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
        correo = request.form.get("correo", "").strip().lower()
        password = request.form.get("password", "")

        if not correo or not password:
            flash("Escribe tu correo y tu contraseña.", "error")
            return render_template("login.html", correo=correo)

        cursor = mysql.connection.cursor()
        cursor.execute("""
            SELECT usuarios.id, usuarios.nombre, usuarios.apellido_p,
                   usuarios.password, usuarios.activo, roles.nombre
            FROM usuarios
            INNER JOIN roles ON usuarios.id_rol = roles.id_rol
            WHERE usuarios.correo = %s
        """, (correo,))
        usuario = cursor.fetchone()
        cursor.close()

        if usuario and check_password_hash(usuario[3], password):
            if usuario[4] == 0:
                flash("Tu cuenta está desactivada.", "error")
                return render_template("login.html", correo=correo)

            session.clear()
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

    hoy = date.today()
    fecha_max_nacimiento = hoy.replace(year=hoy.year - 18)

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

        con.execute("SELECT id FROM usuarios WHERE telefono = %s", (telefono,))
        if con.fetchone():
            con.close()
            flash("El teléfono ya está registrado.", "error")
            return redirect(url_for("registro"))

        con.execute("SELECT id_rol FROM roles WHERE nombre = %s", ("Usuario",))
        rol = con.fetchone()
        if not rol:
            con.close()
            flash("No se encontró el rol Usuario.", "error")
            return redirect(url_for("registro"))

        con.execute("""
            INSERT INTO usuarios
            (nombre, apellido_p, apellido_m, correo, password, telefono,
             fecha_nacimiento, contacto_emergencia, id_rol)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            nombre, apellido_p, apellido_m, correo, generate_password_hash(password),
            telefono, fecha_nacimiento, contacto_emergencia or None, rol[0],
        ))
        mysql.connection.commit()
        con.close()

        session["correo_registrado"] = correo
        return redirect(url_for("registro_listo"))

    return render_template("registro.html", datos={}, fecha_max_nacimiento=fecha_max_nacimiento)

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
    bloqueo = requiere_sesion("Usuario")
    if bloqueo:
        return bloqueo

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

    return render_template("usuario_citas.html", nombre=session["nombre"], medicos=medicos, citas=citas, **fechas_form())

@app.route("/usuario/citas/solicitar", methods=["POST"])
def usuario_solicitar():
    bloqueo = requiere_sesion("Usuario")
    if bloqueo:
        return bloqueo

    id_medico = request.form["id_medico"]
    fecha = request.form["fecha"]
    hora = request.form["hora"]
    modalidad = request.form["modalidad"]
    motivo = request.form["motivo"].strip()

    if fecha < datetime.now().strftime("%Y-%m-%d"):
        flash("No puedes solicitar citas en fechas pasadas.", "error")
        return redirect(url_for("usuario_citas"))

    con = mysql.connection.cursor()
    con.execute("""
        SELECT id FROM usuarios
        INNER JOIN roles ON usuarios.id_rol = roles.id_rol
        WHERE usuarios.id = %s AND roles.nombre = 'Médico'
    """, (id_medico,))
    if not con.fetchone():
        flash("Selecciona un médico válido.", "error")
        con.close()
        return redirect(url_for("usuario_citas"))

    con.execute("""
        SELECT COUNT(*) FROM citas
        WHERE id_medico = %s AND fecha = %s AND hora = %s AND id_estatus = %s
    """, (id_medico, fecha, hora, APROBADA))
    if con.fetchone()[0] > 0:
        flash("El médico ya tiene una cita aprobada en ese horario.", "error")
    else:
        con.execute("""
            SELECT COUNT(*) FROM citas
            WHERE id_paciente = %s AND fecha = %s AND hora = %s
            AND id_estatus NOT IN (%s, %s)
        """, (session["id_usuario"], fecha, hora, RECHAZADA, CANCELADA))
        if con.fetchone()[0] > 0:
            flash("Ya tienes una cita en ese día y horario.", "error")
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
    bloqueo = requiere_sesion("Usuario")
    if bloqueo:
        return bloqueo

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
    bloqueo = requiere_sesion("Usuario")
    if bloqueo:
        return bloqueo

    con = mysql.connection.cursor()
    con.execute("""
        SELECT id_medico, nueva_fecha, nueva_hora FROM citas
        WHERE id_cita = %s AND id_paciente = %s AND id_estatus = %s
    """, (id_cita, session["id_usuario"], REPROGRAMADA))
    cita = con.fetchone()

    if not cita or cita[1] is None:
        flash("Esta propuesta ya no está disponible.", "error")
    elif cita[1] <= date.today():
        flash("La fecha propuesta ya no está disponible.", "error")
    else:
        con.execute("""
            SELECT COUNT(*) FROM citas
            WHERE id_medico = %s AND fecha = %s AND hora = %s
            AND id_estatus = %s AND id_cita != %s
        """, (cita[0], cita[1], cita[2], APROBADA, id_cita))
        if con.fetchone()[0] > 0:
            flash("El horario propuesto ya no está disponible. Puedes cancelar la cita o esperar otra propuesta.", "error")
        else:
            con.execute("""
                UPDATE citas
                SET fecha = nueva_fecha, hora = nueva_hora, id_estatus = %s,
                    nueva_fecha = NULL, nueva_hora = NULL
                WHERE id_cita = %s AND id_paciente = %s AND id_estatus = %s
            """, (APROBADA, id_cita, session["id_usuario"], REPROGRAMADA))
            mysql.connection.commit()
            flash("Aceptaste la nueva fecha.", "success")

    con.close()
    return redirect(url_for("usuario_citas"))

@app.route("/medico/solicitudes")
def medico_solicitudes():
    bloqueo = requiere_sesion("Médico")
    if bloqueo:
        return bloqueo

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

    return render_template("medico_solicitudes.html", nombre=session["nombre"], solicitudes=solicitudes, **fechas_form())

@app.route("/medico/solicitudes/<int:id_cita>/aprobar", methods=["POST"])
def medico_aprobar(id_cita):
    bloqueo = requiere_sesion("Médico")
    if bloqueo:
        return bloqueo

    con = mysql.connection.cursor()
    con.execute("""
        SELECT fecha, hora FROM citas
        WHERE id_cita = %s AND id_medico = %s AND id_estatus = %s
    """, (id_cita, session["id_usuario"], PENDIENTE))
    cita = con.fetchone()

    if not cita:
        flash("Esta solicitud ya fue atendida o no existe.", "error")
    elif cita[0] <= date.today():
        flash("No puedes aprobar una cita de hoy o de una fecha pasada.", "error")
    else:
        con.execute("""
            SELECT COUNT(*) FROM citas
            WHERE id_medico = %s AND fecha = %s AND hora = %s
            AND id_estatus = %s AND id_cita != %s
        """, (session["id_usuario"], cita[0], cita[1], APROBADA, id_cita))
        if con.fetchone()[0] > 0:
            flash("Ya tienes otra cita aprobada a esa hora.", "error")
        else:
            con.execute("""
                UPDATE citas SET id_estatus = %s
                WHERE id_cita = %s AND id_medico = %s AND id_estatus = %s
            """, (APROBADA, id_cita, session["id_usuario"], PENDIENTE))
            mysql.connection.commit()
            flash("La cita fue aprobada.", "success")

    con.close()
    return redirect(url_for("medico_solicitudes"))

@app.route("/medico/solicitudes/<int:id_cita>/rechazar", methods=["POST"])
def medico_rechazar(id_cita):
    bloqueo = requiere_sesion("Médico")
    if bloqueo:
        return bloqueo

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
    bloqueo = requiere_sesion("Médico")
    if bloqueo:
        return bloqueo

    nueva_fecha = request.form.get("nueva_fecha", "")
    nueva_hora = request.form.get("nueva_hora", "")
    nota = request.form.get("nota", "").strip()
    destino = "medico_agenda" if request.form.get("origen") == "agenda" else "medico_solicitudes"

    errores = []
    try:
        nueva_fecha = datetime.strptime(nueva_fecha, "%Y-%m-%d").date()
        if nueva_fecha <= date.today():
            errores.append("Selecciona una fecha posterior a hoy.")
    except ValueError:
        errores.append("Selecciona una fecha válida.")

    if nueva_hora not in HORARIOS:
        errores.append("Selecciona un horario válido.")
    if len(nota) > 300:
        errores.append("La nota admite máximo 300 caracteres.")

    con = mysql.connection.cursor()
    if not errores:
        con.execute("""
            SELECT COUNT(*) FROM citas
            WHERE id_medico = %s AND fecha = %s AND hora = %s
            AND id_estatus = %s AND id_cita != %s
        """, (session["id_usuario"], nueva_fecha, nueva_hora, APROBADA, id_cita))
        if con.fetchone()[0] > 0:
            errores.append("Ya tienes una cita aprobada en ese horario.")

    if errores:
        con.close()
        for error in errores:
            flash(error, "error")
        return redirect(url_for(destino))

    con.execute("""
        UPDATE citas
        SET id_estatus = %s, nueva_fecha = %s, nueva_hora = %s, nota_reprogramacion = %s
        WHERE id_cita = %s AND id_medico = %s AND id_estatus IN (%s, %s)
    """, (REPROGRAMADA, nueva_fecha, nueva_hora, nota or None, id_cita, session["id_usuario"], PENDIENTE, APROBADA))
    cambiadas = con.rowcount
    mysql.connection.commit()
    con.close()

    flash("Se propuso la nueva fecha al paciente." if cambiadas else "Esta cita ya no se puede reprogramar.", "success" if cambiadas else "error")
    return redirect(url_for(destino))

@app.route("/medico/agenda")
def medico_agenda():
    bloqueo = requiere_sesion("Médico")
    if bloqueo:
        return bloqueo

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

    return render_template("medico_agenda.html", nombre=session["nombre"], agenda=agenda, **fechas_form())

@app.route("/medico/citas/<int:id_cita>/realizada", methods=["POST"])
def medico_realizada(id_cita):
    bloqueo = requiere_sesion("Médico")
    if bloqueo:
        return bloqueo

    nota_sesion = request.form.get("nota_sesion", "").strip()
    if len(nota_sesion) > 500:
        flash("La nota de sesión admite máximo 500 caracteres.", "error")
        return redirect(url_for("medico_agenda"))

    con = mysql.connection.cursor()
    con.execute("""
        UPDATE citas SET id_estatus = %s, nota_sesion = %s
        WHERE id_cita = %s AND id_medico = %s
        AND id_estatus = %s AND fecha <= CURDATE()
    """, (REALIZADA, nota_sesion or None, id_cita, session["id_usuario"], APROBADA))
    cambiadas = con.rowcount
    mysql.connection.commit()
    con.close()

    flash("La cita se marcó como realizada." if cambiadas else "Solo puedes marcar como realizada una cita aprobada cuya fecha sea hoy o ya pasó.", "success" if cambiadas else "error")
    return redirect(url_for("medico_agenda"))

@app.route("/medico/pacientes")
def medico_pacientes():
    bloqueo = requiere_sesion("Médico")
    if bloqueo:
        return bloqueo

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
    bloqueo = requiere_sesion("Médico")
    if bloqueo:
        return bloqueo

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

    return render_template("medico_historial.html", nombre=session["nombre"], paciente=paciente, historial=historial)

@app.route("/admin/usuarios")
def admin_usuarios():
    bloqueo = requiere_sesion("Administrador")
    if bloqueo:
        return bloqueo

    
    con = mysql.connection.cursor()
    con.execute("SELECT id_rol, nombre FROM roles ORDER BY id_rol")
    roles = con.fetchall()

    con.execute("""
        SELECT usuarios.id, usuarios.nombre, usuarios.apellido_p, usuarios.apellido_m,
        usuarios.correo, roles.nombre, usuarios.activo, usuarios.id_rol, usuarios.telefono
        FROM usuarios
        INNER JOIN roles ON usuarios.id_rol = roles.id_rol
        ORDER BY usuarios.id
    """)
    usuarios = con.fetchall()

    con.execute("SELECT COUNT(*) FROM usuarios")
    total_usuarios = con.fetchone()[0]
    con.execute("""
        SELECT roles.nombre, COUNT(*) FROM usuarios
        INNER JOIN roles ON usuarios.id_rol = roles.id_rol
        GROUP BY roles.nombre
    """)
    por_rol = dict(con.fetchall())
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
        total_usuarios=total_usuarios,
        total_citas=total_citas,
        total_pendientes=total_pendientes,
        total_pacientes=por_rol.get("Usuario", 0),
        total_medicos=por_rol.get("Médico", 0),
    )

@app.route("/admin/usuarios/guardar", methods=["POST"])
def admin_guardar():
    bloqueo = requiere_sesion("Administrador")
    if bloqueo:
        return bloqueo

    id_usuario = request.form.get("id_usuario", "").strip()
    nombre = request.form.get("nombre", "").strip()
    apellido_p = request.form.get("apellido_p", "").strip()
    apellido_m = request.form.get("apellido_m", "").strip()
    correo = request.form.get("correo", "").strip().lower()
    telefono = request.form.get("telefono", "").replace(" ", "").replace("-", "")
    id_rol = request.form.get("id_rol", "").strip()
    activo = request.form.get("activo", "").strip()
    password = request.form.get("password", "")

    if id_usuario != "" and not id_usuario.isdigit():
        return "Solicitud incorrecta", 400

    errores = []
    if not nombre:
        errores.append("Escribe el nombre.")
    if not apellido_p:
        errores.append("Escribe el apellido paterno.")
    if not correo or "@" not in correo:
        errores.append("Escribe un correo válido.")
    if len(telefono) != 10 or not telefono.isdigit():
        errores.append("El teléfono debe tener 10 dígitos.")
    if (id_usuario == "" or password != "") and len(password) < 8:
        errores.append("La contraseña debe tener al menos 8 caracteres.")

    con = mysql.connection.cursor()

    if id_usuario != "":
        con.execute("SELECT id_rol, activo FROM usuarios WHERE id = %s", (id_usuario,))
        actual = con.fetchone()
        if not actual:
            con.close()
            abort(404)
        if int(id_usuario) == session["id_usuario"]:
            id_rol, activo = str(actual[0]), str(actual[1])
        elif id_rol.isdigit() and str(actual[0]) != id_rol:
            con.execute(
                "SELECT COUNT(*) FROM citas WHERE id_paciente = %s OR id_medico = %s",
                (id_usuario, id_usuario),
            )
            if con.fetchone()[0] > 0:
                errores.append("Este usuario tiene citas registradas y no puede cambiar de rol. Desactiva la cuenta en su lugar.")

    if activo not in ("0", "1"):
        errores.append("Selecciona un estado válido.")

    con.execute("SELECT id_rol FROM roles WHERE id_rol = %s", (id_rol if id_rol.isdigit() else 0,))
    if not con.fetchone():
        errores.append("Selecciona un rol válido.")

    con.execute("SELECT id FROM usuarios WHERE correo = %s AND id <> %s", (correo, id_usuario or 0))
    if con.fetchone():
        errores.append("El correo ya está registrado.")
    con.execute("SELECT id FROM usuarios WHERE telefono = %s AND id <> %s", (telefono, id_usuario or 0))
    if con.fetchone():
        errores.append("El teléfono ya está registrado.")

    if errores:
        con.close()
        for error in errores:
            flash(error, "error")
        return redirect(url_for("admin_usuarios"))

    if id_usuario == "":
        con.execute("""
            INSERT INTO usuarios (nombre, apellido_p, apellido_m, correo, telefono, password, id_rol, activo)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (nombre, apellido_p, apellido_m, correo, telefono, generate_password_hash(password), int(id_rol), int(activo)))
        mysql.connection.commit()
        flash("El usuario fue registrado correctamente.", "success")
    else:
        con.execute("""
            UPDATE usuarios
            SET nombre = %s, apellido_p = %s, apellido_m = %s, correo = %s, telefono = %s, id_rol = %s, activo = %s
            WHERE id = %s
        """, (nombre, apellido_p, apellido_m, correo, telefono, int(id_rol), int(activo), int(id_usuario)))
        if password != "":
            con.execute("UPDATE usuarios SET password = %s WHERE id = %s", (generate_password_hash(password), int(id_usuario)))
        mysql.connection.commit()
        if int(id_usuario) == session["id_usuario"]:
            session["nombre"] = f"{nombre} {apellido_p}"
        flash("Los datos del usuario fueron actualizados.", "success")

    con.close()
    return redirect(url_for("admin_usuarios"))


@app.route("/admin/usuarios/<int:id_usuario>/estado", methods=["POST"])
def admin_estado(id_usuario):
    bloqueo = requiere_sesion("Administrador")
    if bloqueo:
        return bloqueo

    if id_usuario == session["id_usuario"]:
        flash("No puedes desactivar tu propia cuenta.", "error")
        return redirect(url_for("admin_usuarios"))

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
    bloqueo = requiere_sesion()
    if bloqueo:
        return bloqueo
    hoy = date.today()
    fecha_max_nacimiento = hoy.replace(year=hoy.year - 18)

    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        apellido_p = request.form.get("apellido_p", "").strip()
        apellido_m = request.form.get("apellido_m", "").strip()
        correo = request.form.get("correo", "").strip().lower()
        telefono = request.form.get("telefono", "").replace(" ", "").replace("-", "")
        contacto = request.form.get("contacto_emergencia", "").strip()
        fecha_nacimiento = request.form.get("fecha_nacimiento", "").strip()
        password_actual = request.form.get("password_actual", "")
        password_nueva = request.form.get("password_nueva", "")

        errores = []
        if not nombre:
            errores.append("Escribe tu nombre.")
        if not apellido_p:
            errores.append("Escribe tu apellido paterno.")
        if not correo or "@" not in correo:
            errores.append("Escribe un correo válido.")
        if len(telefono) != 10 or not telefono.isdigit():
            errores.append("El teléfono debe tener 10 dígitos.")
        if len(contacto) > 100:
            errores.append("El contacto de emergencia admite máximo 100 caracteres.")
        try:
            nacimiento = datetime.strptime(fecha_nacimiento, "%Y-%m-%d").date()
            if nacimiento > fecha_max_nacimiento or nacimiento.year < 1900:
                errores.append("Debes ser mayor de edad (18 años o más).")
        except ValueError:
            errores.append("Escribe tu fecha de nacimiento.")

        con = mysql.connection.cursor()
        con.execute("SELECT id FROM usuarios WHERE correo = %s AND id <> %s", (correo, session["id_usuario"]))
        if con.fetchone():
            errores.append("Ese correo ya lo usa otra cuenta.")
        con.execute("SELECT id FROM usuarios WHERE telefono = %s AND id <> %s", (telefono, session["id_usuario"]))
        if con.fetchone():
            errores.append("Ese teléfono ya lo usa otra cuenta.")
            
        if password_actual != "" or password_nueva != "":
            con.execute("SELECT password FROM usuarios WHERE id = %s", (session["id_usuario"],))
            hash_actual = con.fetchone()[0]
            if not check_password_hash(hash_actual, password_actual):
                errores.append("La contraseña actual no es correcta.")
            elif password_nueva == password_actual:
                errores.append("La nueva contraseña debe ser diferente a la actual.")
            if len(password_nueva) < 8:
                errores.append("La nueva contraseña debe tener al menos 8 caracteres.")

        if errores:
            con.close()
            for error in errores:
                flash(error, "error")
            datos = {
                "nombre": nombre, "apellido_p": apellido_p, "apellido_m": apellido_m,
                "correo": correo, "telefono": telefono, "contacto_emergencia": contacto,
                "fecha_nacimiento": fecha_nacimiento,
            }
            return render_template("perfil.html", nombre=session["nombre"], datos=datos, fecha_max_nacimiento=fecha_max_nacimiento)

        con.execute("""
            UPDATE usuarios
            SET nombre = %s, apellido_p = %s, apellido_m = %s, correo = %s,
                telefono = %s, contacto_emergencia = %s, fecha_nacimiento = %s
            WHERE id = %s
        """, (nombre, apellido_p, apellido_m, correo, telefono or None, contacto or None, fecha_nacimiento, session["id_usuario"]))

        if password_nueva != "":
            con.execute("UPDATE usuarios SET password = %s WHERE id = %s", (generate_password_hash(password_nueva), session["id_usuario"]))

        mysql.connection.commit()
        con.close()

        session["nombre"] = f"{nombre} {apellido_p}"
        flash("Tus datos fueron actualizados correctamente.", "success")
        return redirect(url_for("perfil"))

    con = mysql.connection.cursor()
    con.execute("""
        SELECT nombre, apellido_p, apellido_m, correo, telefono, contacto_emergencia, fecha_nacimiento
        FROM usuarios WHERE id = %s
    """, (session["id_usuario"],))
    fila = con.fetchone()
    con.close()

    datos = {
        "nombre": fila[0], "apellido_p": fila[1], "apellido_m": fila[2],
        "correo": fila[3], "telefono": fila[4] or "", "contacto_emergencia": fila[5] or "",
        "fecha_nacimiento": fila[6].isoformat() if fila[6] else "",
    }
    return render_template("perfil.html", nombre=session["nombre"], datos=datos, fecha_max_nacimiento=fecha_max_nacimiento)


if __name__ == "__main__":
    app.run(port=5000)

