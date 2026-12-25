import random

from flask import Flask, render_template, request, url_for, redirect, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin, login_user, login_required, logout_user, current_user, LoginManager
import dotenv, os, colorsys, pymysql, json, requests, re
from werkzeug.middleware.proxy_fix import ProxyFix
import pandas as pd
import geopandas as gpd
from shapely.wkt import loads
import boto3
from botocore.config import Config
from oauthlib.oauth2 import WebApplicationClient

oauth2_client_id = os.getenv("OAUTH2_CLIENT_ID", "")
oauth2_client_secret = os.getenv("OAUTH2_CLIENT_SECRET", "")
oauth2_discovery_url = os.getenv("OAUTH2_DISCOVERY_URL", "")
client = WebApplicationClient(oauth2_client_id)

db = SQLAlchemy()
dotenv.load_dotenv()
app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1, x_prefix=1)
app.config['DEBUG'] = os.environ.get('DEV_ENV', "DEV") == "DEV"
app.config['SERVER_NAME'] = os.getenv('SERVER_NAME', 'localhost:3000')
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'beepboopbeepbeepblop')
if app.config['DEBUG']:
    print("[startup] Running in DEBUG mode")
    os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'

# Set up the database connection
DB_HOST = os.getenv('DB_HOST')
DB_USER = os.getenv('DB_USER')
DB_PASS = os.getenv('DB_PASS')
DB_NAME = os.getenv('DB_NAME')
app.config['SQLALCHEMY_DATABASE_URI'] = f'mysql+pymysql://{DB_USER}:{DB_PASS}@{DB_HOST}/{DB_NAME}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db.init_app(app)

s3_client = boto3.client(
    "s3",
    endpoint_url=os.getenv("S3_HOST"),
    aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
    aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
    region_name=os.getenv("AWS_REGION"),
    config=Config(signature_version="s3v4", s3={"addressing_style": "path"})
)
login_manager = LoginManager()
login_manager.init_app(app)

all_trees_df = pd.DataFrame()
tree_species = []

class Record(db.Model):
    __tablename__ = "records"
    OBJECTID = db.Column(db.Integer, primary_key=True)  # or db.BigInteger if IDs exceed 32-bit
    Species = db.Column(db.String(120), nullable=True)
    Location = db.Column(db.String(255), nullable=True)

class Tree(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    species = db.Column(db.String(100), nullable=False, unique=True)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True, nullable=False)

@app.route('/')
def missing_trees():
    if current_user.is_authenticated:
        return render_template("map.html", type="missing")
    return redirect(url_for('species'))

@app.route('/species')
def species():
    global tree_species
    tree = request.args.get('tree', default=random.choice(tree_species), type=str)
    return render_template('map.html', type="species", tree=tree, species_list=tree_species)

@app.route('/rare')
def rare():
    count = request.args.get('count', default=1, type=int)
    if count < 1:
        count = 1
    elif count > 9:
        count = 9
    return render_template("map.html", type="rare", count=count)

def replace_db_table():
    obj = s3_client.get_object(Bucket="trees", Key="trees.csv")
    print(f"[prep_trees] Loaded trees.csv from S3. Object size: {obj['ContentLength'] / 1024 / 1024:.2f} MB")
    df = pd.read_csv(obj["Body"], engine="python")
    df = df[df['TPStructure'] == 'Full']
    # df = pd.read_csv(TREE_CSV_PATH, engine="python")
    df[['Genus', 'Species']] = df['GenusSpecies'].str.split(' - ', expand=True)
    df = df[['OBJECTID', 'Species', 'Location']]
    df['Species'] = df['Species'].str.lower()
    df['Species'] = df['Species'].str.replace(r'[^a-z ]', '', regex=True)
    df['Species'] = df['Species'].str.strip()
    df = df[df['Species'] != 'unknown']
    df = df[df['Species'] != 'nan']
    df = df[df['Species'].notnull()]
    df = df[df['Species'].notna()]
    print(f"[prep_trees] Loaded {len(df)} trees from CSV")
    df.to_sql(
        name="records",  # Target table name
        con=db.engine,  # Flask-SQLAlchemy engine
        if_exists="replace",  # Options: 'fail', 'replace', 'append'
        index=False  # Prevents writing the DataFrame index as a column
    )

def prep_trees():
    # replace_db_table()
    df = pd.read_sql_table('records', con=db.engine)
    global all_trees_df
    global tree_species
    all_trees_df = df
    print(f"[prep_trees] Done. Loaded {len(df)} trees")
    tree_species = df['Species'].unique().tolist()
    tree_species = [str(species) for species in tree_species]
    tree_species.sort()

def get_found_species():
    resp = requests.get(
        "https://treehopper.xyz/api/cards/binder?user_identifier=eq0sc7jnnkrc&guest=e0f22c05-d761-481e-8ec1-588c76ca3626")
    treelist = resp.json()
    return [re.sub(r'[^a-z ]', '', tree['common'].lower()) for tree in treelist["tiles"] if tree["held"] > 0]

@login_required
@app.route('/uncollected')
def uncollected_species():
    global tree_species
    found_species = get_found_species()
    unique_species = [species.title() for species in tree_species if species not in found_species]
    return render_template('collect.html', species_list=unique_species)

# @login_required
# @app.route('/collect/add', methods=['POST'])
# def add_tree():
#     species = request.form.get('species', default='', type=str).lower()
#     global tree_species
#     found_species = get_found_species()
#     print(species)
#     if species and species in tree_species and species not in found_species:
#         new_tree = Tree(species=species)
#         db.session.add(new_tree)
#         db.session.commit()
#     return redirect(url_for('collect_tree'))

@login_required
@app.route('/sync')
def sync_trees():
    resp = requests.get(
        "https://treehopper.xyz/api/cards/binder?user_identifier=eq0sc7jnnkrc&guest=e0f22c05-d761-481e-8ec1-588c76ca3626")
    treelist = resp.json()
    official = [re.sub(r'[^a-z ]', '', tree['common'].lower()) for tree in treelist["tiles"] if tree["held"] > 0]
    found = get_found_species()
    new_trees = set(official) - set(found)
    wrongly_collected = set(found) - set(official)

    for species in wrongly_collected:
        tree = Tree.query.filter_by(species=species).first()
        print(f"[sync_trees] Removing wrongly collected tree: {species}")
        if tree:
            db.session.delete(tree)
    for species in new_trees:
        print(f"[sync_trees] Adding new tree: {species}")
        new_tree = Tree(species=species)
        db.session.add(new_tree)
    db.session.commit()
    return redirect(url_for('missing_trees'))

def _species_color(idx):
    hue = (idx * 0.618033988749895) % 1.0
    sat = 0.72 if idx % 2 == 0 else 0.90
    val = 0.85 if idx % 3 != 0 else 0.65
    r, g, b = colorsys.hsv_to_rgb(hue, sat, val)
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"

@app.route("/api/points/<string:map_type>")
def points(map_type):
    global all_trees_df
    features = [],
    if map_type == "missing":
        found = get_found_species()
        df_filtered = all_trees_df[~all_trees_df['Species'].isin(found)]
        # Convert the 'Location' column string to shapely Point geometry objects
        df_geom = df_filtered.dropna(subset=['Location']).copy()
        df_geom['Species'] = df_geom['Species'].fillna('unknown')
        df_geom['geometry'] = df_geom['Location'].apply(loads)
        # Assign a distinct hex color to each species using golden-ratio hue spacing
        species_list = sorted(df_geom['Species'].unique())
        species_colors = {sp: _species_color(i) for i, sp in enumerate(species_list)}
        df_geom['color'] = df_geom['Species'].map(species_colors)
        # print(f"[api/points] Returning {len(df_geom)} missing tree points")

        records = df_geom.to_dict('records')
        features = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": record['geometry'].coords[0]}, "properties": {"name": f"<h3>{record['Species'].title()}</h3><p><a href='https://google.com/maps/place/{record['geometry'].coords[0][::-1]}' target='_blank'>Google Maps</a></p><p><a href='https://data.cityofnewyork.us/Environment/Forestry-Tree-Points/hn5i-inap/explore/query/SELECT%0A%20%20%60objectid%60%2C%0A%20%20%60dbh%60%2C%0A%20%20%60tpstructure%60%2C%0A%20%20%60tpcondition%60%2C%0A%20%20%60stumpdiameter%60%2C%0A%20%20%60plantingspaceglobalid%60%2C%0A%20%20%60geometry%60%2C%0A%20%20%60globalid%60%2C%0A%20%20%60genusspecies%60%2C%0A%20%20%60createddate%60%2C%0A%20%20%60updateddate%60%2C%0A%20%20%60planteddate%60%2C%0A%20%20%60riskrating%60%2C%0A%20%20%60riskratingdate%60%2C%0A%20%20%60location%60%0AWHERE%20%60objectid%60%20%3D%20{record['OBJECTID']}%0AORDER%20BY%20%60objectid%60%20ASC%20NULL%20LAST/page/filter' target='_blank'>NYC Open Data</a></p>", "color": record['color']}} for record in records]
    elif map_type == "rare":
        count = request.args.get('count', default=1, type=int)
        if count < 1:
            count = 1
        elif count > 9:
            count = 9
        if current_user.is_authenticated:
            found = get_found_species()
            df_filtered = all_trees_df[~all_trees_df['Species'].isin(found)]
        else:
            df_filtered = all_trees_df
        species_counts = df_filtered['Species'].value_counts()
        rare_species = species_counts[species_counts <= count].index.tolist()
        df_rare = df_filtered[df_filtered['Species'].isin(rare_species)]
        df_geom = df_rare.dropna(subset=['Location']).copy()
        df_geom['Species'] = df_geom['Species'].fillna('unknown')
        df_geom['geometry'] = df_geom['Location'].apply(loads)
        species_list = sorted(df_geom['Species'].unique())
        species_colors = {sp: _species_color(i) for i, sp in enumerate(species_list)}
        df_geom['color'] = df_geom['Species'].map(species_colors)
        # print(f"[api/points] Returning {len(df_geom)} rare tree points (count <= {count})")

        records = df_geom.to_dict('records')
        features = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": record['geometry'].coords[0]}, "properties": {"name": record['Species'].title(), "color": record['color']}} for record in records]
    elif map_type == "species":
        species = request.args.get('tree', default=random.choice(tree_species), type=str).lower()
        df_filtered = all_trees_df[all_trees_df['Species'] == species]
        df_geom = df_filtered.dropna(subset=['Location']).copy()
        df_geom['Species'] = df_geom['Species'].fillna('unknown')
        df_geom['geometry'] = df_geom['Location'].apply(loads)
        df_geom['color'] = "#2f5d3a"
        records = df_geom.to_dict('records')
        features = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": record['geometry'].coords[0]}, "properties": {"name": record['Species'].title(), "color": record['color']}} for record in records]
    elif map_type == "test":
        features = [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [-73.9857, 40.7484]},
                "properties": {"name": "Midtown", "category": "hub", "color": "#00FF00"},
            },
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [-73.9969, 40.6892]},
                "properties": {"name": "Brooklyn Bridge area", "category": "landmark", "color": "#FF0000"},
            },
        ]
    # print(map_type)
    geojson = {
        "type": "FeatureCollection",
        "features": features,
    }
    return jsonify(geojson)

def get_provider_cfg():
    return requests.get(oauth2_discovery_url, timeout=10).json()

def is_local_request():
    return request.host == f"localhost:{os.getenv('PORT', 5000)}"

def build_external_url(endpoint):
    redirect_uri = url_for(endpoint, _external=True)
    return redirect_uri if is_local_request() else redirect_uri.replace("http://", "https://")

@login_manager.user_loader
def load_user(user_id):
    return User.query.filter_by(id=user_id).first()

@app.route('/login', methods=['GET', 'POST'])
def login():
    print("[login] Starting login process")
    google_provider_cfg = get_provider_cfg()
    request_uri = client.prepare_request_uri(
        google_provider_cfg["authorization_endpoint"],
        redirect_uri=build_external_url("login_callback"),
        scope=["openid", "email", "profile"],
    )
    return redirect(request_uri)

@app.route('/login/redirect')
def login_callback():
    code = request.args.get("code")
    if not code:
        return redirect(url_for("missing_trees"))

    google_provider_cfg = get_provider_cfg()
    token_endpoint = google_provider_cfg["token_endpoint"]

    authorization_response = request.url if is_local_request() else request.url.replace("http://", "https://")
    redirect_url = request.base_url if is_local_request() else request.base_url.replace("http://", "https://")

    token_url, headers, body = client.prepare_token_request(
        token_endpoint,
        authorization_response=authorization_response,
        redirect_url=redirect_url,
        code=code,
    )
    token_response = requests.post(
        token_url,
        headers=headers,
        data=body,
        auth=(oauth2_client_id, oauth2_client_secret),
        timeout=10,
    )

    client.parse_request_body_response(json.dumps(token_response.json()))
    uri, headers, body = client.add_token(google_provider_cfg["userinfo_endpoint"])
    userinfo_response = requests.get(
        uri if is_local_request() else uri.replace("http://", "https://"),
        headers=headers,
        data=body,
        timeout=10,
    )

    if userinfo_response.json().get("email"):
        users_email = userinfo_response.json()["email"].lower()
        user = User.query.filter_by(email=users_email).first()
        if user is None:
            print(f"[login] User not found: {users_email}")
            return redirect(url_for("missing_trees"))
        login_user(user)
        return redirect(url_for("missing_trees"))

    return redirect(url_for("missing_trees"))

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for("missing_trees"))

@app.route('/health')
def health():
    return jsonify({"status": "ok"}), 200

with app.app_context():  # Needed for DB operations
    prep_trees()

if __name__ == "__main__":
    with app.app_context():  # Needed for DB operations
        db.create_all()      # Creates the database and tables
    app.run(host='0.0.0.0', port=os.getenv('PORT', 5000), threaded=False)