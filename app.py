import random

from flask import Flask, render_template, request, url_for, redirect, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin, login_user, login_required, logout_user, current_user, LoginManager
import dotenv, os, colorsys, pymysql, json, requests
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

def prep_trees():
    # print(f"[prep_trees] Loading tree data from {TREE_CSV_PATH}")
    obj = s3_client.get_object(Bucket="trees", Key="trees.csv")
    print(f"[prep_trees] Loaded trees.csv from S3. Object size: {obj['ContentLength']/1024/1024:.2f} MB")
    df = pd.read_csv(obj["Body"], engine="python")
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
    global all_trees_df
    global tree_species
    all_trees_df = df
    tree_species = df['Species'].unique().tolist()
    tree_species = [str(species) for species in tree_species]
    tree_species.sort()

def get_found_species():
    global all_trees_df
    found = Tree.query.all()
    found = [str(tree.species) for tree in found]
    found.sort()
    return found

@login_required
@app.route('/collect')
def collect_tree():
    global tree_species
    found_species = get_found_species()
    unique_species = [species.title() for species in tree_species if species not in found_species]
    return render_template('collect.html', species_list=unique_species)

@login_required
@app.route('/collect/add', methods=['POST'])
def add_tree():
    species = request.form.get('species', default='', type=str).lower()
    global tree_species
    found_species = get_found_species()
    print(species)
    if species and species in tree_species and species not in found_species:
        new_tree = Tree(species=species)
        db.session.add(new_tree)
        db.session.commit()
    return redirect(url_for('collect_tree'))

@login_required
@app.route('/collect/previous')
def previous_trees():
    found = [
        "okame cherry",
        "patmore green ash",
        "prariefire crabapple",
        "akebono yoshino cherry",
        "heritage oak",
        "sargent cherry",
        "robin hill serviceberry",
        "royal raindrops crabapple",
        "merlot european bird cherry",
        "mt fuji cherry",
        "snow goose cherry",
        "prairie gold quaking aspen",
        "wildfire black gum",
        "presidential gold ginkgo",
        "european mountain ash",
        "emerald pagoda japanese snowbell",
        "athena elm",
        "prairie titan kentucky coffee tree",
        "valley forge american elm",
        "apricot",
        "common fig",
        "new horizon elm",
        "pioneer elm",
        "cherokee sweetgum",
        "winter king green hawthorn",
        "chinese fringetree",
        "european/common pear",
        "briotii ruby red horsechestnut",
        "poplar",
        "helene witch hazel",
        "grandmaster sweetgum",
        "natchez crapemyrtle",
        "striped maple",
        "sweetbay",
        "korean oak",
        "hickory",
        "frontier elm",
        "bunchberry dogwood",
        "eastern hemlock",
        "carolina silverbell",
        "shantung maple",
        "blue atlas cedar",
        "crape myrtle",
        "chokecherry",
        "summer charm peking lilac",
        "royal burgundy flowering cherry",
        "flame amur maple",
        "hybrid elm",
        "green mountain silver linden",
        "mcsentry american linden",
        "sienna glen maple",
        "brandywine red maple",
        "first blush flowering cherry",
        "legend american linden",
        "bosque chinese elm",
        "maple",
        "imperial thornless honeylocust",
        "globosa european dwarf cherry",
        "ivory silk japanese tree lilac",
        "triumph elm",
        "crippsii golden hinoki cypress",
        "pond cypress",
        "japanese black pine",
        "shagbark hickory",
        "riversii european beech",
        "shangri la ginkgo",
        "gold rush dawn redwood",
        "overcup oak",
        "twowing silverbell",
        "silver fir",
        "pacific brilliance pin oak",
        "morris debonair bald cypress",
        "yellow birch",
        "european alder",
        "emerald sunshine elm",
        "balsam fir",
        "tamarack",
        "oklahoma redbud",
        "japanese stewartia",
        "slippery elm",
        "bitternut hickory",
        "american chestnut",
        "continental appeal american linden",
        "common silverbell",
        "happidaze sweetgum",
        "prospector elm",
        "scots pine",
        "turkey oak",
        "pignut hickory",
        "white fir",
        "red buckeye",
        "beacon swamp white oak",
        "devils walkingstick",
        "northern catalpa",
        "sweet birch",
        "star magnolia",
        "boxelder",
        "american snowbell",
        "sourwood",
        "black maple",
        "southern catalpa",
        "canadian serviceberry",
        "cockspur hawthorn",
        "american witchhazel",
        "oriental spruce",
        "alternateleaf dogwood",
        "golden glory cornelian cherry dogwood",
        "european smoketree",
        "crimson point cherry plum",
        "chinese juniper",
        "cardinal crabapple",
        "canada red chokecherry",
        "baumanni horsechestnut",
        "forest pansy eastern redbud",
        "autumn brilliance serviceberry",
        "lilac chastetree",
        "european beech",
        "fort mcnair ruby red horsechestnut",
        "chinese magnolia",
        "bhutan pine",
        "constellation dogwood",
        "european turkey oak",
        "horsechestnut",
        "amur corktree",
        "diane witch hazel",
        "largeleaf linden",
        "austrian pine",
        "magnifica hackberry",
        "cucumber tree",
        "tupelo tower black gum",
        "bowhall red maple",
        "morton glossy elm",
        "english elm",
        "catalpa",
        "common serviceberry",
        "variegata zelkova",
        "corinthian littleleaf linden",
        "duraheat river birch",
        "kwanzan flowering cherry",
        "worplesdon sweetgum",
        "starburst amur maackia",
        "newport cherry plum",
        "wireless zelkova",
        "columnar ginkgo",
        "harvest gold crabapple",
        "autumn blaze red maple",
        "red rage black gum",
        "japanese snowbell",
        "boulevard american linden",
        "caucasian linden",
        "european hackberry",
        "norway spruce",
        "windover gold ginkgo",
        "praire sentinal hackberry",
        "patriot elm",
        "regal prince oak",
        "jefferson elm",
        "southern red oak",
        "cornelian cherry",
        "amur maple",
        "english yew",
        "white willow",
        "red horsechestnut",
        "sassafras",
        "post oak",
        "chinese crabapple",
        "japanese flowering crabapple",
        "bejing gold peking lilac",
        "european white birch",
        "autumnalis higan cherry",
        "atlantic white cedar",
        "princeton sentry ginkgo",
        "yoshino cherry",
        "bigtooth aspen",
        "green pillar pin oak",
        "southern magnolia",
        "sargents apple",
        "frank jr red maple",
        "glenlevyn littleleaf linden",
        "willow",
        "spruce",
        "silktree",
        "ohio buckeye",
        "japanese maple",
        "ruby vase persian ironwood",
        "rose lanterns goldenraintree",
        "autumn gold ginkgo",
        "chinese chestnut",
        "state street miyabe maple",
        "japanese cedar",
        "quaking aspen",
        "weeping willow",
        "eastern cottonwood",
        "fastigiata goldenraintree",
        "japanese hornbeam",
        "red pine",
        "atlas cedar",
        "eastern white pine",
        "persian ironwood",
        "snowcone japanese snowbell",
        "eastern redcedar",
        "american holly",
        "allegheny serviceberry",
        "peking tree lilac",
        "appalachian red eastern redbud",
        "shumards oak",
        "heritage river birch",
        "halka thornless honeylocust",
        "fairmont ginkgo",
        "shingle oak",
        "tree of heaven",
        "osage orange",
        "shawnee brave bald cypress",
        "slender silhouette sweetgum",
        "columbia london planetree",
        "mushashino zelkova",
        "arborvitae",
        "gold candle goldenraintree",
        "espresso kentucky coffee tree",
        "streetkeeper thornless honeylocust",
        "blackgum",
        "turkish hazelnut",
        "katsura tree",
        "allee chinese elm",
        "silver lining silver linden",
        "hedge maple",
        "bur oak",
        "skyline thornless honeylocust",
        "tuliptree",
        "amur maackia",
        "ash",
        "blue spruce",
        "american hornbeam",
        "douglasfir",
        "white ash",
        "chinkapin oak",
        "greenspire littleleaf linden",
        "village green zelkova",
        "paperbark maple",
        "live oak",
        "oak",
        "black oak",
        "scarlet oak",
        "hophornbeam",
        "sycamore maple",
        "black cherry",
        "accolade elm",
        "american sycamore",
        "american beech",
        "hawthorn",
        "black walnut",
        "regent japanese pagodatree",
        "northern pin oak",
        "common persimmon",
        "dawn redwood",
        "common hackberry",
        "armstrong red maple",
        "sugar maple",
        "cherry",
        "eastern redbud",
        "autumn blaze freeman maple",
        "moraine sweetgum",
        "red sunset red maple",
        "kentucky yellowwood",
        "honeylocust",
        "lagerstroemia",
        "black locust",
        "princeton american elm",
        "green vase zelkova",
        "october glory red maple",
        "upright english oak",
        "exclamation london planetree",
        "flowering dogwood",
        "magnolia",
        "goldenrain tree",
        "red maple",
        "willow oak",
        "common linden",
        "not green leaf japanese flowering cherry",
        "cherry plum",
        "bald cypress",
        "millstone japanese pagodatree",
        "city sprite zelkova",
        "fastigiata european hornbeam",
        "homestead elm",
        "white oak",
        "japanese flowering cherry",
        "crimson king norway maple",
        "sawtooth oak",
        "kousa dogwood",
        "serviceberry",
        "harvest gold mongolian linden",
        "redmond american linden",
        "japanese tree lilac",
        "not green leaf norway maple",
        "holly",
        "hardy rubber tree",
        "horse chestnut",
        "sterling silver linden",
        "freeman maple",
        "silver maple",
        "princesstree",
        "apple",
        "english oak",
        "european hornbeam",
        "northern red oak",
        "norway maple",
        "paper birch",
        "japanese pagoda tree",
        "green ash",
        "river birch",
        "silver linden",
        "kentucky coffeetree",
        "callery pear",
        "frontyard american linden",
        "american basswood",
        "aristocrat callery pear",
        "siberian elm",
        "american elm",
        "bloodgood london planetree",
        "thornless honeylocust",
        "chinese elm",
        "japanese zelkova",
        "green leaf japanese flowering cherry",
        "pine",
        "deodar cedar",
        "swamp white oak",
        "london planetree",
        "magyar ginkgo",
        "pin oak",
        "littleleaf linden",
        "maidenhair tree",
        "mulberry",
        "sweetgum"
    ]
    found.reverse()
    found_species = get_found_species()
    global tree_species
    for species in found:
        if species not in found_species and species in tree_species:
            new_tree = Tree(species=species)
            db.session.add(new_tree)
    db.session.commit()
    return "<h1>Previous trees added to the database.</h1>"

def _species_color(idx):
    hue = (idx * 0.618033988749895) % 1.0
    sat = 0.72 if idx % 2 == 0 else 0.90
    val = 0.85 if idx % 3 != 0 else 0.65
    r, g, b = colorsys.hsv_to_rgb(hue, sat, val)
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"

@app.route("/api/points/<string:map_type>")
def points(map_type):
    global all_trees_df
    found = get_found_species()
    features = [],
    if map_type == "missing":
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
        features = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": record['geometry'].coords[0]}, "properties": {"name": record['Species'].title(), "color": record['color']}} for record in records]
    elif map_type == "rare":
        count = request.args.get('count', default=1, type=int)
        if count < 1:
            count = 1
        elif count > 9:
            count = 9
        if current_user.is_authenticated:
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