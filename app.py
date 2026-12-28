from flask import Flask, render_template, request, redirect, url_for, flash
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from functools import wraps
from config import Config
from models import (
    db, User, Course, Lesson, Enrollment,
    CourseTest, TestQuestion, TestResult
)

app = Flask(__name__)
app.config.from_object(Config)
db.init_app(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != "admin":
            flash("Admin access required.", "danger")
            return redirect(url_for("admin_login"))
        return f(*args, **kwargs)
    return decorated


# ---------- ENSURE DB TABLES + ADMIN EXIST ON STARTUP (Works with Gunicorn/Render) ----------
with app.app_context():
    db.create_all()
    if not User.query.filter_by(username="admin").first():
        admin = User(
            username="admin",
            name="Super Admin",
            email="admin@learnsphere.local",
            role="admin",
            is_active_account=True,
        )
        admin.set_password("admin123")
        db.session.add(admin)
        db.session.commit()


# ---------- HOME ----------
@app.route("/")
def home():
    courses = []
    if current_user.is_authenticated:
        courses = Course.query.order_by(Course.created_at.desc()).all()
    return render_template("index.html", courses=courses)


@app.route("/index")
def index():
    return redirect(url_for("home"))


# ---------- ADMIN SEPARATE LOGIN (/admin) ----------
@app.route("/admin", methods=["GET", "POST"])
def admin_login():
    if current_user.is_authenticated and current_user.role == "admin":
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        with app.app_context():
            db.create_all()
        username = request.form["username"].strip()
        password = request.form["password"]
        user = User.query.filter_by(username=username).first()

        if user and user.role == "admin" and user.check_password(password):
            login_user(user)
            flash("Welcome to Admin Control Panel!", "success")
            return redirect(url_for("admin_dashboard"))

        flash("Invalid admin credentials. Only admin can login here.", "danger")
        return redirect(url_for("admin_login"))

    return render_template("admin_login.html")


# ---------- REGISTER ----------
@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        with app.app_context():
            db.create_all()
        username = request.form["username"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        role = request.form.get("role", "student").strip().lower()
        if role in ("teacher", "instructor"):
            role = "instructor"
        else:
            role = "student"

        if User.query.filter((User.username == username) | (User.email == email)).first():
            flash("Username or email already exists.", "danger")
            return redirect(url_for("register"))

        user = User(username=username, name=username, email=email, role=role)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash("Registration successful! Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")


# ---------- STUDENT / TEACHER LOGIN ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        # Guarantee tables exist before querying
        with app.app_context():
            db.create_all()

        username = request.form["username"].strip()
        password = request.form["password"]
        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            if user.role == "admin":
                flash("Admins must log in from /admin page.", "warning")
                return redirect(url_for("admin_login"))

            if user.role in ("instructor", "teacher") and not user.is_active_account:
                flash("Your teacher account is deactivated by Admin.", "danger")
                return redirect(url_for("login"))

            login_user(user)
            flash(f"Welcome back, {user.name or user.username}!", "success")
            return redirect(url_for("dashboard"))

        flash("Invalid username or password.", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["GET", "POST"])
@login_required
def logout():
    logout_user()
    flash("Logged out successfully.", "info")
    return redirect(url_for("home"))


# ---------- ADMIN DASHBOARD ----------
@app.route("/admin/dashboard")
@login_required
@admin_required
def admin_dashboard():
    students = User.query.filter_by(role="student").order_by(User.id.desc()).all()
    teachers = User.query.filter(User.role.in_(["instructor", "teacher"])).order_by(User.id.desc()).all()
    total_courses = Course.query.count()
    active_teachers = sum(1 for t in teachers if t.is_active_account)
    return render_template(
        "admin_dashboard.html",
        students=students,
        teachers=teachers,
        total_courses=total_courses,
        active_teachers=active_teachers,
    )


@app.route("/admin/create-teacher", methods=["POST"])
@login_required
@admin_required
def admin_create_teacher():
    username = request.form.get("username", "").strip()
    name = request.form.get("name", "").strip() or username
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").strip()

    if not username or not email or not password:
        flash("All fields are required.", "warning")
        return redirect(url_for("admin_dashboard"))

    if User.query.filter((User.username == username) | (User.email == email)).first():
        flash("Username or email already exists.", "danger")
        return redirect(url_for("admin_dashboard"))

    teacher = User(username=username, name=name, email=email, role="instructor", is_active_account=True)
    teacher.set_password(password)
    db.session.add(teacher)
    db.session.commit()
    flash(f"Teacher account '{username}' created successfully!", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/teacher/<int:teacher_id>/toggle", methods=["POST"])
@login_required
@admin_required
def admin_toggle_teacher(teacher_id):
    teacher = User.query.get_or_404(teacher_id)
    teacher.is_active_account = not teacher.is_active_account
    db.session.commit()
    status = "Activated" if teacher.is_active_account else "Deactivated"
    flash(f"Teacher '{teacher.username}' {status}.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/teacher/<int:teacher_id>/delete", methods=["POST"])
@login_required
@admin_required
def admin_delete_teacher(teacher_id):
    teacher = User.query.get_or_404(teacher_id)
    username = teacher.username
    db.session.delete(teacher)
    db.session.commit()
    flash(f"Teacher '{username}' deleted.", "info")
    return redirect(url_for("admin_dashboard"))


# ---------- COURSES ----------
@app.route("/courses")
@login_required
def courses_list():
    courses = Course.query.order_by(Course.created_at.desc()).all()
    return render_template("index.html", courses=courses)


@app.route("/course/<int:course_id>")
@login_required
def course_detail(course_id):
    course = Course.query.get_or_404(course_id)
    lessons = Lesson.query.filter_by(course_id=course_id).order_by(Lesson.order_index, Lesson.id).all()
    tests = CourseTest.query.filter_by(course_id=course_id).all()

    enrolled = False
    if current_user.is_authenticated and current_user.role == "student":
        enrolled = Enrollment.query.filter_by(
            student_id=current_user.id, course_id=course_id
        ).first() is not None

    my_results = {}
    if current_user.is_authenticated and current_user.role == "student":
        for r in TestResult.query.filter_by(student_id=current_user.id).all():
            my_results[r.test_id] = r

    return render_template(
        "course.html",
        course=course,
        lessons=lessons,
        tests=tests,
        enrolled=enrolled,
        my_results=my_results,
    )


@app.route("/enroll/<int:course_id>", methods=["POST"])
@login_required
def enroll(course_id):
    if current_user.role != "student":
        flash("Only students can enroll.", "danger")
        return redirect(url_for("course_detail", course_id=course_id))
    existing = Enrollment.query.filter_by(
        student_id=current_user.id, course_id=course_id
    ).first()
    if not existing:
        db.session.add(Enrollment(student_id=current_user.id, course_id=course_id))
        db.session.commit()
        flash("Enrolled successfully!", "success")
    else:
        flash("Already enrolled.", "info")
    return redirect(url_for("course_detail", course_id=course_id))


# ---------- TEACHER ----------
@app.route("/instructor/courses")
@login_required
def instructor_courses():
    if current_user.role not in ("instructor", "admin"):
        flash("Only instructors can access this panel.", "danger")
        return redirect(url_for("dashboard"))
    courses = Course.query.filter_by(teacher_id=current_user.id).all()
    stats = {
        "my_courses": len(courses),
        "total_courses": Course.query.count(),
        "total_users": User.query.count(),
        "total_enrollments": Enrollment.query.count(),
    }
    return render_template("dashboard.html", courses=courses, enrollments=None, results=[], stats=stats)


@app.route("/teacher/course/create", methods=["GET", "POST"])
@login_required
def create_course():
    if current_user.role not in ("instructor", "admin"):
        flash("Only instructors can create courses.", "danger")
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "Programming").strip() or "Programming"
        level = request.form.get("level", "Beginner").strip() or "Beginner"
        if not title:
            flash("Title required.", "warning")
            return redirect(url_for("create_course"))
        course = Course(
            title=title,
            description=description,
            category=category,
            level=level,
            teacher_id=current_user.id,
        )
        db.session.add(course)
        db.session.commit()
        flash(f"Course '{title}' created!", "success")
        return redirect(url_for("course_detail", course_id=course.id))
    return render_template("create_course.html")


@app.route("/teacher/course/<int:course_id>/edit", methods=["GET", "POST"])
@login_required
def edit_course(course_id):
    course = Course.query.get_or_404(course_id)
    if current_user.role not in ("instructor", "admin") or (
        course.teacher_id != current_user.id and current_user.role != "admin"
    ):
        flash("Permission denied.", "danger")
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        course.title = request.form.get("title", "").strip()
        course.description = request.form.get("description", "").strip()
        course.category = request.form.get("category", "Programming").strip()
        course.level = request.form.get("level", "Beginner").strip()
        db.session.commit()
        flash("Course updated.", "success")
        return redirect(url_for("course_detail", course_id=course.id))
    return render_template("edit_course.html", course=course)


@app.route("/teacher/course/<int:course_id>/delete", methods=["POST"])
@login_required
def delete_course(course_id):
    course = Course.query.get_or_404(course_id)
    if current_user.role not in ("instructor", "admin") or (
        course.teacher_id != current_user.id and current_user.role != "admin"
    ):
        flash("Permission denied.", "danger")
        return redirect(url_for("dashboard"))
    title = course.title
    db.session.delete(course)
    db.session.commit()
    flash(f"Course '{title}' deleted.", "info")
    return redirect(url_for("dashboard"))


@app.route("/teacher/lesson/add/<int:course_id>", methods=["POST"])
@login_required
def add_lesson(course_id):
    course = Course.query.get_or_404(course_id)
    if course.teacher_id != current_user.id and current_user.role != "admin":
        flash("Permission denied.", "danger")
        return redirect(url_for("course_detail", course_id=course_id))
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    video_url = request.form.get("video_url", "").strip()
    if title:
        db.session.add(Lesson(course_id=course_id, title=title, content=content, video_url=video_url))
        db.session.commit()
        flash("Lesson added.", "success")
    return redirect(url_for("course_detail", course_id=course_id))


@app.route("/teacher/lesson/delete/<int:lesson_id>", methods=["POST"])
@login_required
def delete_lesson(lesson_id):
    lesson = Lesson.query.get_or_404(lesson_id)
    course = Course.query.get_or_404(lesson.course_id)
    if current_user.role not in ("instructor", "admin") or (
        course.teacher_id != current_user.id and current_user.role != "admin"
    ):
        flash("Permission denied.", "danger")
        return redirect(url_for("course_detail", course_id=course.id))
    db.session.delete(lesson)
    db.session.commit()
    flash("Lesson deleted.", "info")
    return redirect(url_for("course_detail", course_id=course.id))


# ---------- ASSESSMENTS ----------
@app.route("/teacher/course/<int:course_id>/test/create", methods=["POST"])
@login_required
def create_test(course_id):
    course = Course.query.get_or_404(course_id)
    if current_user.role not in ("instructor", "admin") or (
        course.teacher_id != current_user.id and current_user.role != "admin"
    ):
        flash("Permission denied.", "danger")
        return redirect(url_for("course_detail", course_id=course_id))

    title = request.form.get("title", "Course Assessment").strip()
    instructions = request.form.get("instructions", "").strip()
    external_link = request.form.get("external_link", "").strip()

    test = CourseTest(
        course_id=course_id,
        title=title,
        instructions=instructions,
        external_link=external_link,
    )
    db.session.add(test)
    db.session.commit()
    flash("Assessment created! Now add questions below.", "success")
    return redirect(url_for("course_detail", course_id=course_id))


@app.route("/teacher/test/<int:test_id>/question/add", methods=["POST"])
@login_required
def add_test_question(test_id):
    test = CourseTest.query.get_or_404(test_id)
    course = Course.query.get_or_404(test.course_id)

    if current_user.role not in ("instructor", "admin") or (
        course.teacher_id != current_user.id and current_user.role != "admin"
    ):
        flash("Permission denied.", "danger")
        return redirect(url_for("course_detail", course_id=course.id))

    q_text = request.form.get("question_text", "").strip()
    opt_a = request.form.get("option_a", "").strip()
    opt_b = request.form.get("option_b", "").strip()
    opt_c = request.form.get("option_c", "").strip()
    opt_d = request.form.get("option_d", "").strip()
    correct = request.form.get("correct_option", "A").strip().upper()

    if q_text and opt_a and opt_b and opt_c and opt_d:
        db.session.add(TestQuestion(
            test_id=test_id,
            question_text=q_text,
            option_a=opt_a,
            option_b=opt_b,
            option_c=opt_c,
            option_d=opt_d,
            correct_option=correct,
        ))
        db.session.commit()
        flash("Question added.", "success")
    else:
        flash("Please fill all question fields.", "warning")

    return redirect(url_for("course_detail", course_id=course.id))


@app.route("/test/<int:test_id>/submit", methods=["POST"])
@login_required
def submit_test(test_id):
    if current_user.role != "student":
        flash("Only students can take assessments.", "danger")
        return redirect(url_for("home"))

    test = CourseTest.query.get_or_404(test_id)
    existing = TestResult.query.filter_by(test_id=test.id, student_id=current_user.id).first()
    if existing:
        flash("You have already completed and claimed this assessment.", "info")
        return redirect(url_for("course_detail", course_id=test.course_id))

    score = 0
    total = len(test.questions)
    for q in test.questions:
        chosen = request.form.get(f"q_{q.id}", "").strip().upper()
        if chosen == q.correct_option:
            score += 1

    result = TestResult(
        test_id=test.id,
        student_id=current_user.id,
        score=score,
        total=total,
        claimed=True,
    )
    db.session.add(result)
    db.session.commit()

    flash(f"🎉 Assessment submitted & claimed! Your score: {score}/{total}", "success")
    return redirect(url_for("course_detail", course_id=test.course_id))


# ---------- DASHBOARD ----------
@app.route("/dashboard")
@login_required
def dashboard():
    if current_user.role == "admin":
        return redirect(url_for("admin_dashboard"))

    total_courses = Course.query.count()
    total_users = User.query.count()
    total_enrollments = Enrollment.query.count()

    if current_user.role == "student":
        enrollments = Enrollment.query.filter_by(student_id=current_user.id).all()
        results = TestResult.query.filter_by(student_id=current_user.id).all()
        stats = {
            "my_enrollments": len(enrollments),
            "total_courses": total_courses,
            "total_users": total_users,
            "total_enrollments": total_enrollments,
        }
        return render_template(
            "dashboard.html",
            courses=None,
            enrollments=enrollments,
            results=results,
            stats=stats,
        )

    courses = Course.query.filter_by(teacher_id=current_user.id).all()
    stats = {
        "my_courses": len(courses),
        "total_courses": total_courses,
        "total_users": total_users,
        "total_enrollments": total_enrollments,
    }
    return render_template("dashboard.html", courses=courses, enrollments=None, results=[], stats=stats)


@app.route("/profile")
@login_required
def profile():
    return render_template("profile.html")


if __name__ == "__main__":
    app.run(debug=True)