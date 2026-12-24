// Drops a tube of cloth on a body and lets it hang until it is still.
//
// The cloth is a grid of points that wraps around the body. Every small step moves the points by gravity
// and then corrects them: threads may not stretch, cloth may not enter the body or itself. The top rows
// are pulled into the knotted waist while the rest hangs free.
//
// drape <input> <output> <pull frames> <settle frames> <steps per frame>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <vector>

struct Point {
    float x, y, z;
};
static inline Point operator+(Point a, Point b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
static inline Point operator-(Point a, Point b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
static inline Point operator*(Point a, float s) { return {a.x * s, a.y * s, a.z * s}; }
static inline float dot(Point a, Point b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static inline float length(Point a) { return std::sqrt(dot(a, a)); }

// How the cotton behaves. Smaller softness means a stiffer link.
const float BEND_SOFTNESS = 1.2e-4f, SHEAR_SOFTNESS = 2e-6f;
const float LAYER_GAP = .0048f;      // two layers of cloth stay this far apart, in metres
const float SKIN_GAP = .005f;        // and this far from the body
const float FRICTION = .1f, LAYER_FRICTION = .12f;
const float CALM_PULLING = .97f, CALM_SETTLING = .985f;  // speed kept after one frame
const float GRAVITY = 9.8f;

/** Distance to the body at any place, read from a grid. Negative means inside. */
struct Body {
    int nx, ny, nz;
    float low[3], step;
    std::vector<float> values;

    float at(int i, int j, int k) const { return values[(size_t(i) * ny + j) * nz + k]; }

    float distance(Point p) const {
        float x = std::clamp((p.x - low[0]) / step, 0.f, nx - 1.001f);
        float y = std::clamp((p.y - low[1]) / step, 0.f, ny - 1.001f);
        float z = std::clamp((p.z - low[2]) / step, 0.f, nz - 1.001f);
        int i = int(x), j = int(y), k = int(z);
        x -= i; y -= j; z -= k;
        auto across = [&](int b, int c) { return at(i, j + b, k + c) * (1 - x) + at(i + 1, j + b, k + c) * x; };
        return (across(0, 0) * (1 - y) + across(1, 0) * y) * (1 - z) + (across(0, 1) * (1 - y) + across(1, 1) * y) * z;
    }

    Point outward(Point p) const {
        float e = step * .7f;
        Point slope = {
            distance({p.x + e, p.y, p.z}) - distance({p.x - e, p.y, p.z}),
            distance({p.x, p.y + e, p.z}) - distance({p.x, p.y - e, p.z}),
            distance({p.x, p.y, p.z + e}) - distance({p.x, p.y, p.z - e}),
        };
        float size = length(slope);
        return size > 1e-9f ? slope * (1 / size) : Point{0, 0, 1};
    }
};

struct Link {
    int a, b;
    float rest, softness;
};

template <class T> static void read(FILE* file, T* values, size_t count) {
    if (fread(values, sizeof(T), count, file) != count) { fprintf(stderr, "The input ends too early.\n"); exit(1); }
}

int main(int argc, char** argv) {
    if (argc != 6) { fprintf(stderr, "drape <input> <output> <pull frames> <settle frames> <steps per frame>\n"); return 1; }
    const int pull = atoi(argv[3]), settle = atoi(argv[4]), steps = atoi(argv[5]);
    const float dt = 1.f / 60 / steps;

    Body body;
    int around, down;
    FILE* file = fopen(argv[1], "rb");
    if (!file) { perror(argv[1]); return 1; }
    read(file, &around, 1); read(file, &down, 1);
    read(file, &body.nx, 1); read(file, &body.ny, 1); read(file, &body.nz, 1);
    read(file, body.low, 3); read(file, &body.step, 1);
    body.values.resize(size_t(body.nx) * body.ny * body.nz);
    read(file, body.values.data(), body.values.size());
    const int count = around * down;
    std::vector<Point> now(count), goal(count), next, speed(count, {0, 0, 0});
    std::vector<int> held(count);
    read(file, now.data(), count); read(file, goal.data(), count); read(file, held.data(), count);
    fclose(file);
    const std::vector<Point> start = now;
    next = now;
    std::vector<float> loose(count);
    for (int i = 0; i < count; i++) loose[i] = held[i] ? 0.f : 1.f;

    // Rest lengths are measured on the flat cloth, not across the round tube.
    auto id = [&](int row, int column) { return row * around + (column % around + around) % around; };
    const float thread = length(start[1] - start[0]);
    std::vector<Link> links;
    auto link = [&](int a, int b, float softness) {
        int apart = std::abs(a % around - b % around);
        apart = std::min(apart, around - apart);
        float height = length(start[id(a / around, 0)] - start[id(b / around, 0)]);
        links.push_back({a, b, std::hypot(apart * thread, height), softness});
    };
    for (int odd = 0; odd < 2; odd++) for (int r = 0; r < down; r++) for (int c = odd; c < around; c += 2) link(id(r, c), id(r, c + 1), 0);
    for (int odd = 0; odd < 2; odd++) for (int r = odd; r + 1 < down; r += 2) for (int c = 0; c < around; c++) link(id(r, c), id(r + 1, c), 0);
    for (int r = 0; r + 1 < down; r++) for (int c = 0; c < around; c++) {
        link(id(r, c), id(r + 1, c + 1), SHEAR_SOFTNESS);
        link(id(r, c + 1), id(r + 1, c), SHEAR_SOFTNESS);
    }
    for (int r = 0; r < down; r++) for (int c = 0; c < around; c++) link(id(r, c), id(r, c + 2), BEND_SOFTNESS);
    for (int r = 0; r + 2 < down; r++) for (int c = 0; c < around; c++) link(id(r, c), id(r + 2, c), BEND_SOFTNESS);
    for (int r = 0; r < down; r++) for (int c = 0; c < around; c++) link(id(r, c), id(r, c + 4), BEND_SOFTNESS * 3);
    std::vector<float> reach(count);     // no point can be further from the waist than its thread is long
    for (int i = 0; i < count; i++) reach[i] = length(start[i] - start[i % around]);

    // Neighbour search, so that layers of cloth do not pass through each other.
    const float cell = LAYER_GAP * 1.6f;
    const int buckets = 2 * count + 1;
    std::vector<int> first(buckets + 1), order(count);
    std::vector<std::pair<int, int>> close;
    auto bucket = [&](int i, int j, int k) {
        return int((unsigned(i * 92837111) ^ unsigned(j * 689287499) ^ unsigned(k * 283923481)) % unsigned(buckets));
    };
    auto place = [&](Point p, int out[3]) {
        out[0] = int(std::floor(p.x / cell)); out[1] = int(std::floor(p.y / cell)); out[2] = int(std::floor(p.z / cell));
    };
    auto findClose = [&]() {
        int at[3], sum = 0;
        std::fill(first.begin(), first.end(), 0);
        for (int i = 0; i < count; i++) { place(next[i], at); first[bucket(at[0], at[1], at[2])]++; }
        for (int i = 0; i < buckets; i++) { sum += first[i]; first[i] = sum; }
        first[buckets] = sum;
        for (int i = 0; i < count; i++) { place(next[i], at); order[--first[bucket(at[0], at[1], at[2])]] = i; }
        close.clear();
        for (int i = 0; i < count; i++) {
            place(next[i], at);
            for (int x = -1; x < 2; x++) for (int y = -1; y < 2; y++) for (int z = -1; z < 2; z++) {
                int b = bucket(at[0] + x, at[1] + y, at[2] + z);
                for (int m = first[b]; m < first[b + 1]; m++) {
                    int j = order[m];
                    if (j <= i) continue;
                    Point gap = next[i] - next[j];
                    if (dot(gap, gap) >= cell * cell) continue;
                    int rows = std::abs(i / around - j / around), columns = std::abs(i % around - j % around);
                    columns = std::min(columns, around - columns);
                    if (rows > 2 || columns > 2) close.push_back({i, j});
                }
            }
        }
    };

    const int total = (pull + settle) * steps;
    for (int step = 0; step < total; step++) {
        float time = std::min(1.f, (step + 1.f) / (pull * steps)), eased = time * time * (3 - 2 * time);
        float calm = std::pow(step > pull * steps ? CALM_SETTLING : CALM_PULLING, 1.f / steps);
        for (int i = 0; i < count; i++) {
            if (!loose[i]) { next[i] = start[i] + (goal[i] - start[i]) * eased; continue; }
            speed[i] = speed[i] * calm;
            speed[i].z -= GRAVITY * dt;
            float size = length(speed[i]), most = .25f * LAYER_GAP / dt;
            if (size > most) speed[i] = speed[i] * (most / size);
            next[i] = now[i] + speed[i] * dt;
        }
        for (const Link& l : links) {
            float weight = loose[l.a] + loose[l.b];
            if (!weight) continue;
            Point gap = next[l.a] - next[l.b];
            float size = length(gap);
            if (size < 1e-9f) continue;
            Point fix = gap * ((l.rest - size) / (weight + l.softness / (dt * dt)) / size);
            next[l.a] = next[l.a] + fix * loose[l.a];
            next[l.b] = next[l.b] - fix * loose[l.b];
        }
        for (int i = around; i < count; i++) {
            if (!loose[i]) continue;
            Point hang = next[i] - next[i % around];
            float size = length(hang);
            if (size > reach[i]) next[i] = next[i % around] + hang * (reach[i] / size);
        }
        if (step % 6 == 0) findClose();
        for (auto [i, j] : close) {
            float weight = loose[i] + loose[j];
            Point gap = next[i] - next[j];
            float size = length(gap);
            if (!weight || size >= LAYER_GAP || size < 1e-9f) continue;
            Point fix = gap * ((LAYER_GAP - size) / size / weight);
            next[i] = next[i] + fix * loose[i];
            next[j] = next[j] - fix * loose[j];
            Point moveI = next[i] - now[i], moveJ = next[j] - now[j], shared = (moveI + moveJ) * .5f;
            if (loose[i]) next[i] = next[i] + (shared - moveI) * LAYER_FRICTION;
            if (loose[j]) next[j] = next[j] + (shared - moveJ) * LAYER_FRICTION;
        }
        for (int i = 0; i < count; i++) {
            if (!loose[i]) continue;
            float depth = body.distance(next[i]) - SKIN_GAP;
            if (depth < 0) {
                Point out = body.outward(next[i]);
                next[i] = next[i] - out * depth;
                Point move = next[i] - now[i], slide = move - out * dot(move, out);
                float size = length(slide), grip = FRICTION * -depth;
                next[i] = next[i] - slide * (size <= grip ? 1.f : grip / size);
            }
            next[i].z = std::max(next[i].z, .004f);
        }
        for (int i = 0; i < count; i++) {
            speed[i] = (next[i] - now[i]) * (1 / dt);
            now[i] = next[i];
        }
    }

    file = fopen(argv[2], "wb");
    if (!file) { perror(argv[2]); return 1; }
    fwrite(now.data(), sizeof(Point), count, file);
    fclose(file);
    double energy = 0;
    for (const Point& v : speed) energy += dot(v, v);
    printf("still moving at %.3f m/s\n", std::sqrt(energy / count));
}
