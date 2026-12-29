"""Pre-KO reference motion.

`procedural`: keyframed fight poses in anatomical joint angles (degrees), splined in time.
This is a stand-in for real fight motion; `bvh` (mocap / dispatch clips) is the intended
source and plugs in behind the same interface: sample(t) -> (q_ref dict, root_ref).

Pose angles are anatomical, so the same pose works on any rig: shoulder 'abd' is absolute
elevation (-90 arm hanging, 0 horizontal) and is converted with each rig's rest offset.
"""
import numpy as np

POSES = {
    # orthodox stance, left lead, facing -Y. All eyeballed, not from footage.
    'stance': {
        'thigh_L_flex': 28, 'shin_L_flex': 32, 'foot_L_dorsi': 4, 'thigh_L_abd': 6,
        'thigh_R_flex': -8, 'shin_R_flex': 22, 'foot_R_dorsi': 14, 'thigh_R_abd': 8,
        'spine_flex': 8, 'chest_flex': 6, 'neck_flex': 8,
        'upper_arm_L_abd': -62, 'upper_arm_L_flex': 50, 'forearm_L_flex': 112,
        'upper_arm_R_abd': -70, 'upper_arm_R_flex': 35, 'forearm_R_flex': 122,
    },
    # weight driven forward over the lead leg, rear hand extended (a cross / reach)
    'lunge': {
        'thigh_L_flex': 48, 'shin_L_flex': 55, 'foot_L_dorsi': 7, 'thigh_L_abd': 6,
        'thigh_R_flex': -22, 'shin_R_flex': 12, 'foot_R_dorsi': -12, 'thigh_R_abd': 8,
        'spine_flex': 16, 'chest_flex': 10, 'chest_twist': 22, 'spine_twist': 8, 'neck_flex': 4,
        'neck_twist': -20,
        'upper_arm_L_abd': -62, 'upper_arm_L_flex': 45, 'forearm_L_flex': 118,
        'upper_arm_R_abd': -12, 'upper_arm_R_flex': 80, 'forearm_R_flex': 12,
    },
    # straight right on the spot (owner 2026-11-15): the lunge's arm and trunk turn, rear foot
    # kept flatter so the sole does not skate while it drives
    'cross': {
        'thigh_L_flex': 42, 'shin_L_flex': 48, 'foot_L_dorsi': 7, 'thigh_L_abd': 6,
        'thigh_R_flex': -14, 'shin_R_flex': 16, 'foot_R_dorsi': 4, 'thigh_R_abd': 8,
        'spine_flex': 14, 'chest_flex': 9, 'chest_twist': 22, 'spine_twist': 8, 'neck_flex': 4,
        'neck_twist': -20,
        'upper_arm_L_abd': -62, 'upper_arm_L_flex': 45, 'forearm_L_flex': 118,
        'upper_arm_R_abd': -12, 'upper_arm_R_flex': 80, 'forearm_R_flex': 12,
    },
    # giving ground: weight on the rear leg, trunk upright to slightly back, guard high
    'retreat': {
        'thigh_L_flex': 30, 'shin_L_flex': 14, 'foot_L_dorsi': -12, 'thigh_L_abd': 6,
        'thigh_R_flex': 12, 'shin_R_flex': 28, 'foot_R_dorsi': 14, 'thigh_R_abd': 8,
        'spine_flex': -4, 'chest_flex': -2, 'neck_flex': 6,
        'upper_arm_L_abd': -55, 'upper_arm_L_flex': 60, 'forearm_L_flex': 105,
        'upper_arm_R_abd': -65, 'upper_arm_R_flex': 45, 'forearm_R_flex': 120,
    },
    # misread: she reads a kick from her left as low and drops both hands to catch it at her lead
    # thigh: trunk folds and turns toward the kick, eyes down on it, chin uncovered (owner
    # 2026-11-12). Eyeballed.
    'catch_low_L': {
        'thigh_L_flex': 36, 'shin_L_flex': 44, 'foot_L_dorsi': 8, 'thigh_L_abd': 8,
        'thigh_R_flex': -4, 'shin_R_flex': 32, 'foot_R_dorsi': 16, 'thigh_R_abd': 8,
        'spine_flex': 20, 'chest_flex': 14, 'chest_twist': 18, 'spine_twist': 8,
        'neck_flex': 22, 'neck_twist': -6,
        'upper_arm_L_abd': -68, 'upper_arm_L_flex': 22, 'forearm_L_flex': 62,
        'upper_arm_R_abd': -52, 'upper_arm_R_flex': 58, 'forearm_R_flex': 48,
    },
    # misread: covers a body feint: elbows tucked, forearms across the stomach, trunk crunched
    # forward, eyes down on the feint, chin open (owner 2026-11-12). Eyeballed.
    'cover_body': {
        'thigh_L_flex': 26, 'shin_L_flex': 30, 'foot_L_dorsi': 4, 'thigh_L_abd': 6,
        'thigh_R_flex': -8, 'shin_R_flex': 22, 'foot_R_dorsi': 14, 'thigh_R_abd': 8,
        'spine_flex': 6, 'chest_flex': 4, 'neck_flex': 10,
        'upper_arm_L_abd': -84, 'upper_arm_L_flex': 4, 'forearm_L_flex': 52,
        'upper_arm_R_abd': -85, 'upper_arm_R_flex': 2, 'forearm_R_flex': 56,
    },
    # hook KO, slump then fall back (owner 2026-11-13): knees fold deep with the hips dropping
    # behind the heels, so the slumped body sits down instead of pitching forward; then the trunk
    # is thrown back over the hips (momentum of the sit), neck limp. Eyeballed.
    'sit_back': {'thigh_L_flex': 95, 'shin_L_flex': 120, 'foot_L_dorsi': 28,
                 'thigh_R_flex': 85, 'shin_R_flex': 110, 'foot_R_dorsi': 24,
                 'thigh_L_abd': 10, 'thigh_R_abd': 12},
    'hunch_back': {'spine_flex': -4, 'chest_flex': 14, 'neck_flex': 30, 'head_flex': 10},   # shoulders round, lower back upright
    # legs lock and tip her back: hips extend, knees straight, toes come up (heels take the
    # weight), so the body pivots backward over the heels instead of forward over the toes
    # tonic pike (owner 2026-11-14 hook_chair_gnp): knees locked straight, hips flexed so the heels
    # lift off the canvas when the core curls, ankles pointed just inside the -45 deg stop (past it
    # they chattered on the limit: QA jitter; the bake 'pointe' layer adds the rest); L/R uneven
    # limp and organic while laid out (owner 2026-11-14): knees a little bent, legs fallen apart,
    # feet relaxed; head rolled to one side
    'legs_limp_splay': {'thigh_L_flex': 9, 'thigh_L_abd': 12, 'shin_L_flex': 16, 'foot_L_dorsi': -18,
                        'thigh_R_flex': 4, 'thigh_R_abd': 8, 'shin_R_flex': 9, 'foot_R_dorsi': -14},
    'head_rolled_limp': {'neck_twist': 28, 'neck_lat': 10, 'head_lat': 6, 'neck_flex': 4},
    'pike_legs_locked': {'thigh_L_flex': -10, 'shin_L_flex': 0, 'foot_L_dorsi': -43, 'thigh_L_abd': -3,
                         'thigh_R_flex': -12, 'shin_R_flex': 0, 'foot_R_dorsi': -42, 'thigh_R_abd': -5},
    'lock_back': {'thigh_L_flex': -16, 'shin_L_flex': 0, 'foot_L_dorsi': 14,
                  'thigh_R_flex': -12, 'shin_R_flex': 0, 'foot_R_dorsi': 12},
    'trunk_throw_back': {'spine_flex': -14, 'chest_flex': -10, 'spine_lat': 3, 'chest_lat': 2},
    # KO posturing targets (Animation Bible vocabulary)
    'rigid_trunk': {'spine_flex': 0, 'chest_flex': 0, 'spine_lat': 0, 'chest_lat': 0,
                    'spine_twist': 0, 'chest_twist': 0, 'neck_flex': 0, 'neck_lat': 0,
                    'neck_twist': 0, 'head_flex': 0},
    'extensor_legs_hard': {'thigh_L_flex': -5, 'shin_L_flex': 0, 'foot_L_dorsi': -45,
                           'thigh_R_flex': -5, 'shin_R_flex': 0, 'foot_R_dorsi': -45,
                           'thigh_L_abd': -4, 'thigh_R_abd': -4},
    'fencing_escalated': {'upper_arm_L_abd': -5, 'upper_arm_L_flex': 60, 'forearm_L_flex': 0,
                          'hand_L_flex': -30,
                          'upper_arm_R_abd': -40, 'upper_arm_R_flex': 55, 'forearm_R_flex': 140,
                          'hand_R_flex': 55},
    'arms_forward': {'upper_arm_L_abd': -15, 'upper_arm_L_flex': 85, 'forearm_L_flex': 8,
                     'upper_arm_R_abd': -15, 'upper_arm_R_flex': 85, 'forearm_R_flex': 8},
    'fencing_L': {'upper_arm_L_abd': -10, 'upper_arm_L_flex': 70, 'forearm_L_flex': 5,
                  'upper_arm_R_abd': -50, 'upper_arm_R_flex': 40, 'forearm_R_flex': 130},
    'extensor_legs': {'thigh_L_flex': 0, 'shin_L_flex': 0, 'foot_L_dorsi': -35,
                      'thigh_R_flex': 0, 'shin_R_flex': 0, 'foot_R_dorsi': -35,
                      'thigh_L_abd': 0, 'thigh_R_abd': 0},
    'decorticate': {'upper_arm_L_abd': -75, 'upper_arm_L_flex': 30, 'forearm_L_flex': 135,
                    'upper_arm_R_abd': -75, 'upper_arm_R_flex': 30, 'forearm_R_flex': 135,
                    'hand_L_flex': 50, 'hand_R_flex': 50},
    # wheel-kick GNP archetype
    'loose_guard_asym': {   # guard sags but hands stay up; one elbow opens, the other closes
        'upper_arm_L_abd': -66, 'upper_arm_L_flex': 52, 'forearm_L_flex': 84, 'hand_L_flex': 50,
        'upper_arm_R_abd': -72, 'upper_arm_R_flex': 30, 'forearm_R_flex': 138, 'hand_R_flex': 55},
    'slump_forward': {'spine_flex': 9, 'chest_flex': 7, 'neck_flex': 14, 'head_flex': 5,
                      'spine_lat': 0, 'chest_lat': 0, 'spine_twist': 0, 'chest_twist': 0},
    'fencing_mid': {'upper_arm_L_abd': -40, 'upper_arm_L_flex': 62, 'forearm_L_flex': 40,
                    'hand_L_flex': 55, 'upper_arm_L_twist': 25,
                    'upper_arm_R_abd': -62, 'upper_arm_R_flex': 42, 'forearm_R_flex': 142,
                    'hand_R_flex': 60, 'upper_arm_R_twist': 25},
    'shoulders_forward': {'chest_flex': 20, 'spine_flex': 8, 'neck_flex': 12, 'head_flex': 4},
    'scissor_legs': {'thigh_L_flex': 8, 'thigh_L_abd': -12, 'shin_L_flex': 4, 'foot_L_dorsi': -35,
                     'thigh_R_flex': -6, 'thigh_R_abd': -10, 'shin_R_flex': 0, 'foot_R_dorsi': -35},
    'ankles_crossed': {'thigh_L_flex': 3, 'thigh_L_abd': -22, 'thigh_L_twist': 12, 'shin_L_flex': 6,
                       'foot_L_dorsi': -45, 'foot_L_inv': 15,
                       'thigh_R_flex': -5, 'thigh_R_abd': -22, 'thigh_R_twist': 12, 'shin_R_flex': 0,
                       'foot_R_dorsi': -45, 'foot_R_inv': 15},
    'fencing_max': {'upper_arm_L_abd': -8, 'upper_arm_L_flex': 68, 'forearm_L_flex': 0,
                    'hand_L_flex': 65, 'upper_arm_L_twist': 35,
                    'upper_arm_R_abd': -48, 'upper_arm_R_flex': 50, 'forearm_R_flex': 148,
                    'hand_R_flex': 68, 'upper_arm_R_twist': 35},
    'shoulders_max': {'chest_flex': 24, 'spine_flex': 5, 'neck_flex': 18, 'head_flex': 6},
    # tonic posture demos (2026-11-11). Twist sign follows fencing_mid's convention (+ = inward,
    # pronating); checked visually on Mosin, not numerically.
    'arms_up_sym': {'upper_arm_L_abd': -12, 'upper_arm_L_flex': 88, 'forearm_L_flex': 12,
                    'hand_L_flex': 45, 'upper_arm_L_twist': 15,
                    'upper_arm_R_abd': -12, 'upper_arm_R_flex': 88, 'forearm_R_flex': 12,
                    'hand_R_flex': 45, 'upper_arm_R_twist': 15},
    'decerebrate': {'upper_arm_L_abd': -84, 'upper_arm_L_flex': 4, 'forearm_L_flex': 0,
                    'hand_L_flex': 55, 'upper_arm_L_twist': 45,
                    'upper_arm_R_abd': -84, 'upper_arm_R_flex': 4, 'forearm_R_flex': 0,
                    'hand_R_flex': 55, 'upper_arm_R_twist': 45},
    'arch_neck': {'spine_flex': -6, 'chest_flex': -4, 'neck_flex': -22, 'head_flex': -10,
                  'spine_lat': 0, 'chest_lat': 0, 'spine_twist': 0, 'chest_twist': 0},
    'decorticate_tight': {'upper_arm_L_abd': -78, 'upper_arm_L_flex': 38, 'forearm_L_flex': 140,
                          'hand_L_flex': 62, 'upper_arm_L_twist': 20,
                          'upper_arm_R_abd': -78, 'upper_arm_R_flex': 38, 'forearm_R_flex': 140,
                          'hand_R_flex': 62, 'upper_arm_R_twist': 20},
    # exaggerated, deliberately unequal left/right versions (owner 2026-11-12: "more extreme,
    # looks too perfect"). Wrists sit at their +70 limit on the lead side.
    'slump_hard': {'spine_flex': 24, 'chest_flex': 22, 'neck_flex': 34, 'head_flex': 12,
                   'spine_lat': 5, 'chest_lat': 4, 'spine_twist': 6, 'chest_twist': 8},
    # shut off going forward (owner 2026-11-15): knees and hips fold under the falling weight,
    # lead leg deeper, trunk folds over; she drops toward her knees instead of toppling as a plank
    'buckle_forward': {'thigh_L_flex': 62, 'shin_L_flex': 95, 'foot_L_dorsi': 18,
                       'thigh_R_flex': 30, 'shin_R_flex': 85, 'foot_R_dorsi': -10,
                       'spine_flex': 18, 'chest_flex': 14},
    'knees_give': {'thigh_L_flex': 14, 'shin_L_flex': 22, 'foot_L_dorsi': 6,
                   'thigh_R_flex': 8, 'shin_R_flex': 14, 'foot_R_dorsi': 2},
    'arms_forward_ragged': {'upper_arm_L_abd': -10, 'upper_arm_L_flex': 92, 'forearm_L_flex': 6,
                            'hand_L_flex': 40, 'upper_arm_R_abd': -28, 'upper_arm_R_flex': 64,
                            'forearm_R_flex': 38, 'hand_R_flex': 55},
    'fencing_extreme': {'upper_arm_L_abd': 2, 'upper_arm_L_flex': 82, 'forearm_L_flex': 0,
                        'hand_L_flex': 70, 'upper_arm_L_twist': 45,
                        'upper_arm_R_abd': -30, 'upper_arm_R_flex': 64, 'forearm_R_flex': 150,
                        'hand_R_flex': 68, 'upper_arm_R_twist': 38},
    'arms_up_extreme': {'upper_arm_L_abd': -4, 'upper_arm_L_flex': 104, 'forearm_L_flex': 4,
                        'hand_L_flex': 70, 'upper_arm_L_twist': 32,
                        'upper_arm_R_abd': -22, 'upper_arm_R_flex': 86, 'forearm_R_flex': 28,
                        'hand_R_flex': 58, 'upper_arm_R_twist': 12},
    'decorticate_extreme': {'upper_arm_L_abd': -82, 'upper_arm_L_flex': 46, 'forearm_L_flex': 150,
                            'hand_L_flex': 70, 'upper_arm_L_twist': 32,
                            'upper_arm_R_abd': -70, 'upper_arm_R_flex': 30, 'forearm_R_flex': 142,
                            'hand_R_flex': 62, 'upper_arm_R_twist': 14},
    'decerebrate_extreme': {'upper_arm_L_abd': -88, 'upper_arm_L_flex': -12, 'forearm_L_flex': 0,
                            'hand_L_flex': 70, 'upper_arm_L_twist': 72,
                            'upper_arm_R_abd': -78, 'upper_arm_R_flex': 0, 'forearm_R_flex': 6,
                            'hand_R_flex': 60, 'upper_arm_R_twist': 56},
    'extensor_legs_ragged': {'thigh_L_flex': -8, 'shin_L_flex': 0, 'foot_L_dorsi': -45, 'thigh_L_abd': -8,
                             'thigh_L_twist': 14, 'thigh_R_flex': 2, 'shin_R_flex': 6,
                             'foot_R_dorsi': -36, 'thigh_R_abd': 3, 'thigh_R_twist': -6},
    'arch_neck_hard': {'spine_flex': -16, 'chest_flex': -12, 'neck_flex': -36, 'head_flex': -18,
                       'spine_lat': 4, 'chest_lat': 3, 'spine_twist': 5, 'chest_twist': 6},
    'curl_core_hard': {'spine_flex': 34, 'chest_flex': 26, 'neck_flex': 36, 'spine_lat': -6,
                       'chest_twist': -8},
    'curl_core': {'spine_flex': 25, 'chest_flex': 18, 'neck_flex': 25},
    # head kick (2026-11-12): the neck springs back to neutral after the whip, arms drop loose
    'neck_neutral': {'neck_flex': 0, 'neck_lat': 0, 'neck_twist': 0, 'head_flex': 0, 'head_lat': 0},
    # uppercut / teeter back (2026-11-12): shoulders roll forward (no scapula DoF: upper arms
    # adduct and turn in across the chest, elbows bent), chest curls; chin lifts (neck extends)
    'shoulders_roll_fwd': {'upper_arm_L_abd': -64, 'upper_arm_L_flex': 46, 'upper_arm_L_twist': 34,
                           'forearm_L_flex': 96, 'hand_L_flex': 55,
                           'upper_arm_R_abd': -58, 'upper_arm_R_flex': 38, 'upper_arm_R_twist': 28,
                           'forearm_R_flex': 84, 'hand_R_flex': 48},
    'chin_up': {'neck_flex': -30, 'head_flex': -16},
    # lying on her back the heavier end stays down: curling at the lumbar spine lifts the legs,
    # curling at the thoracic (chest) joint lifts the upper back off the mat
    'upper_back_curl': {'chest_flex': 30, 'spine_flex': 6, 'chest_lat': -4, 'chest_twist': -5},
    # a failed catch while drifting back: hips and trunk lean forward, ankles dorsiflex
    'teeter_catch': {'spine_flex': 14, 'chest_flex': 10, 'thigh_L_flex': 14, 'thigh_R_flex': 10,
                     'foot_L_dorsi': 12, 'foot_R_dorsi': 10, 'shin_L_flex': 8, 'shin_R_flex': 6},
    # uppercut + hook follow-up (owner 2026-11-16 "arms extended straight"): after the follow-up both
    # arms lock straight, elbows at 0, raised toward the ceiling lying on her back; L/R uneven
    # (v3 owner 2026-11-16 13:26: "one arm angled higher, one lower") left swept up past vertical
    # toward her head, right low toward her hip and lifted off the mat; both elbows locked
    # face-down rest (owner 2026-11-17: a tucked chin face down reads inorganic): the head rolls
    # onto one cheek, the neck slightly extended rather than flexed
    'head_rest_cheek_R': {'neck_flex': -8, 'neck_lat': -14, 'neck_twist': -70, 'head_flex': -4, 'head_lat': -8},
    'head_rest_cheek_L': {'neck_flex': -8, 'neck_lat': 14, 'neck_twist': 70, 'head_flex': -4, 'head_lat': 8},
    # arms that trail the fall instead of reaching for the canvas (no protective reaction)
    'arms_trail': {'upper_arm_L_abd': -80, 'upper_arm_L_flex': -15, 'forearm_L_flex': 20, 'hand_L_flex': 20,
                   'upper_arm_R_abd': -80, 'upper_arm_R_flex': -15, 'forearm_R_flex': 20, 'hand_R_flex': 20},
    'arms_extended_straight': {'upper_arm_L_abd': -8, 'upper_arm_L_flex': 128, 'forearm_L_flex': 0,
                               'hand_L_flex': 60, 'upper_arm_L_twist': 45,
                               'upper_arm_R_abd': -26, 'upper_arm_R_flex': 38, 'forearm_R_flex': 0,
                               'hand_R_flex': 55, 'upper_arm_R_twist': 45},
    # springy load (owner 2026-11-15 note): knees and hips fold shallow under the dropping weight
    # (not the deep chair sit); an overshoot shape on light damping makes them rebound once
    # hook follow-up lying down: head whipped to her right and left there (twist sign measured on
    # izzy_uppercut_spring_001: the left-cheek impulse drives neck_twist negative)
    'head_whipped_R': {'neck_twist': -38, 'neck_lat': -8, 'head_lat': -6, 'neck_flex': 4},
    # escalated legs (owner 2026-11-16): knees locked, ankles crossed (v4: the L leg lifts and swings across (legs_crossed_high), then the L knee bends (28 deg) and the L ankle drops across onto the R shin (legs_crossed_pike): measured L ankle 8 cm past and 8 cm above the R ankle, shins in contact; straight-kneed crossing jammed knee against knee), pointed but kept
    # off the -45 deg stop (crossed feet chattered there: QA jitter); the core curl lifts the heels
    # (v5 owner 2026-11-16 13:26: "legs extended: glutes, quads and calves contracted, ballerina
    # point") knees locked straight, hips extended, feet pointed just inside the -45 deg stop (the
    # bake pointe layer adds the arch). Ankles crossed L over R: the L leg rides a little higher,
    # adducted across; shin-shin contact is excluded for this take (knees jammed otherwise)
    'legs_crossed_high': {'thigh_L_flex': 6, 'thigh_L_abd': -20, 'thigh_L_twist': 8, 'shin_L_flex': 0,
                          'foot_L_dorsi': -40, 'foot_L_inv': 8,
                          'thigh_R_flex': -6, 'thigh_R_abd': -9, 'thigh_R_twist': 6, 'shin_R_flex': 0,
                          'foot_R_dorsi': -40, 'foot_R_inv': 6},
    'legs_crossed_pike': {'thigh_L_flex': -2, 'thigh_L_abd': -17, 'thigh_L_twist': 8, 'shin_L_flex': 0,
                          'foot_L_dorsi': -40, 'foot_L_inv': 8,
                          'thigh_R_flex': -8, 'thigh_R_abd': -9, 'thigh_R_twist': 6, 'shin_R_flex': 0,
                          'foot_R_dorsi': -40, 'foot_R_inv': 6},
    'knees_load': {'thigh_L_flex': 48, 'shin_L_flex': 78, 'foot_L_dorsi': 20, 'thigh_L_abd': 8,
                   'thigh_R_flex': 42, 'shin_R_flex': 70, 'foot_R_dorsi': 18, 'thigh_R_abd': 10},
    # rear-naked choke, both seated (owner 2026-11-16, track G). Eyeballed.
    # long sit leaning back into him, knees a little bent, feet relaxed
    'seated_long': {'thigh_L_flex': 96, 'shin_L_flex': 22, 'foot_L_dorsi': -12, 'thigh_L_abd': 4,
                    'thigh_R_flex': 98, 'shin_R_flex': 14, 'foot_R_dorsi': -10, 'thigh_R_abd': 3,
                    'spine_flex': -4, 'chest_flex': 4, 'neck_flex': 18, 'head_flex': 8,
                    'upper_arm_L_abd': -70, 'upper_arm_L_flex': 20, 'forearm_L_flex': 40,
                    'upper_arm_R_abd': -70, 'upper_arm_R_flex': 20, 'forearm_R_flex': 40},
    # hand fight: both hands on his forearm under her chin, chin tucked; (a) two-on-one pull down,
    # (b) right hand peels at his wrist while the left pulls at the elbow
    # tonic posturing while out in the hold (2026-11-18: 'arms_forward' at 8 deg read as
    # hyperextended elbows): arms lift forward with the elbows clearly bent
    # wrists flex hard like the strike takes' tonic posture (owner 2026-11-18)
    # 2026-11-18 (owner: still read as hyperextended): the elbows were bent 34-84 deg; the look came
    # from the shoulder rolling forward (upper-arm internal twist 41-68 deg turned the elbow up and
    # back). Forward lift 70 -> 45, twist held near neutral, elbows a little more bent
    # the owner's comparison (2026-11-18): the earlier forward shoulder roll kept (lift ~70, inward
    # roll ~50), elbows nearly straight (12 deg: not driven into the 0 deg stop)
    'arms_forward_straight_roll': {'upper_arm_L_abd': -25, 'upper_arm_L_flex': 70, 'upper_arm_L_twist': 50, 'forearm_L_flex': 12, 'hand_L_flex': 62,
                                   'upper_arm_R_abd': -28, 'upper_arm_R_flex': 64, 'upper_arm_R_twist': 48, 'forearm_R_flex': 14, 'hand_R_flex': 68},
    'arms_forward_bent': {'upper_arm_L_abd': -40, 'upper_arm_L_flex': 45, 'upper_arm_L_twist': 8, 'forearm_L_flex': 45, 'hand_L_flex': 62,
                          'upper_arm_R_abd': -42, 'upper_arm_R_flex': 42, 'upper_arm_R_twist': 10, 'forearm_R_flex': 50, 'hand_R_flex': 68},
    # standing hold: feet planted shoulder width, knees soft, same hand fight
    'stand_base': {'thigh_L_flex': 8, 'shin_L_flex': 14, 'foot_L_dorsi': 4, 'thigh_L_abd': 8,
                   'thigh_R_flex': 6, 'shin_R_flex': 12, 'foot_R_dorsi': 4, 'thigh_R_abd': 8,
                   'spine_flex': -2, 'chest_flex': 2, 'neck_flex': 18, 'head_flex': 8,
                   'upper_arm_L_abd': -70, 'upper_arm_L_flex': 20, 'forearm_L_flex': 40,
                   'upper_arm_R_abd': -70, 'upper_arm_R_flex': 20, 'forearm_R_flex': 40},
    # lifted onto her toes / off the ground: feet reach down for the canvas
    'lifted_feet': {'foot_L_dorsi': -30, 'foot_R_dorsi': -26, 'shin_L_flex': 10, 'shin_R_flex': 16},
    # coming round on the canvas: arms by her sides, legs loose, head free
    'groggy_lying': {'upper_arm_L_abd': -72, 'upper_arm_L_flex': 10, 'forearm_L_flex': 30, 'hand_L_flex': 15,
                     'upper_arm_R_abd': -70, 'upper_arm_R_flex': 14, 'forearm_R_flex': 36, 'hand_R_flex': 15,
                     'thigh_L_flex': 18, 'thigh_L_abd': 10, 'shin_L_flex': 30, 'thigh_R_flex': 10, 'thigh_R_abd': 8,
                     'shin_R_flex': 20, 'neck_flex': 4, 'neck_twist': 15},
    'hand_fight_a': {'upper_arm_L_abd': -40, 'upper_arm_L_flex': 58, 'forearm_L_flex': 122, 'hand_L_flex': 25,
                     'upper_arm_R_abd': -40, 'upper_arm_R_flex': 58, 'forearm_R_flex': 122, 'hand_R_flex': 25,
                     'neck_flex': 24, 'head_flex': 10, 'chest_flex': 6},
    'hand_fight_b': {'upper_arm_L_abd': -34, 'upper_arm_L_flex': 64, 'forearm_L_flex': 128, 'hand_L_flex': 30,
                     'upper_arm_R_abd': -50, 'upper_arm_R_flex': 46, 'forearm_R_flex': 112, 'hand_R_flex': 35,
                     'neck_flex': 22, 'head_flex': 8, 'neck_twist': -10, 'chest_flex': 8, 'chest_twist': -6,
                     'shin_L_flex': 36, 'shin_R_flex': 10},
    'arms_drop': {'upper_arm_L_abd': -72, 'upper_arm_L_flex': 22, 'forearm_L_flex': 38, 'hand_L_flex': 30,
                  'upper_arm_R_abd': -76, 'upper_arm_R_flex': 16, 'forearm_R_flex': 52, 'hand_R_flex': 35},
}

# standing hand-fight variants for segment-by-segment authoring (2026-11-18), full poses over
# stand_base: reach back over her shoulders for his head, two-on-one pull down on his forearm,
# bend forward at the hips to drag him over. Eyeballed.
POSES['stand_reach_back'] = {**POSES['stand_base'], 'upper_arm_L_abd': 10, 'upper_arm_L_flex': 130, 'forearm_L_flex': 95,
                             'upper_arm_R_abd': 5, 'upper_arm_R_flex': 125, 'forearm_R_flex': 100, 'neck_flex': 12, 'chest_flex': -6}
POSES['stand_pull_down'] = {**POSES['stand_base'], 'upper_arm_L_abd': -60, 'upper_arm_L_flex': 35, 'forearm_L_flex': 120, 'hand_L_flex': 35,
                            'upper_arm_R_abd': -62, 'upper_arm_R_flex': 30, 'forearm_R_flex': 125, 'hand_R_flex': 35,
                            'neck_flex': 26, 'head_flex': 12, 'chest_flex': 8}
POSES['stand_lean_forward'] = {**POSES['stand_pull_down'], 'spine_flex': 18, 'chest_flex': 14, 'thigh_L_flex': 30, 'shin_L_flex': 30,
                               'thigh_R_flex': 24, 'shin_R_flex': 26}

# hand-fight poses are full poses over the seated base (the blender reads a missing joint as 0)
_HF = {k: dict(POSES[k]) for k in ('hand_fight_a', 'hand_fight_b')}
for _k in ('hand_fight_a', 'hand_fight_b'):
    POSES[_k] = {**POSES['seated_long'], **_HF[_k]}
    _arms = {k: v for k, v in _HF[_k].items() if not k.startswith(('thigh', 'shin', 'foot'))}
    POSES['stand_' + _k] = {**POSES['stand_base'], **_arms}                    # standing
    POSES['lift_' + _k] = {**POSES['stand_base'], **_arms, **POSES['lifted_feet']}   # lifted


def smooth(u):
    u = np.clip(u, 0.0, 1.0)
    return u * u * (3 - 2 * u)


def dsmooth(u):
    return np.where((u > 0) & (u < 1), 6 * u * (1 - u), 0.0)


class Procedural:
    """keys: [{t, pose, advance}] - `advance` = forward pelvis travel (m) reached at that key."""

    def __init__(self, keys):
        self.keys = sorted(keys, key=lambda k: k['t'])

    def sample(self, t):
        ks = self.keys
        i = max(0, min(len(ks) - 2, int(np.searchsorted([k['t'] for k in ks], t, 'right')) - 1))
        a, b = ks[i], ks[i + 1] if len(ks) > 1 else ks[i]
        span = max(b['t'] - a['t'], 1e-6)
        u = (t - a['t']) / span
        w, dw = float(smooth(u)), float(dsmooth(u)) / span
        pa, pb = POSES[a['pose']], POSES[b['pose']]
        q = {k: (1 - w) * pa.get(k, 0.0) + w * pb.get(k, 0.0) for k in set(pa) | set(pb)}
        qd = {k: dw * (pb.get(k, 0.0) - pa.get(k, 0.0)) for k in set(pa) | set(pb)}
        adv = (1 - w) * a.get('advance', 0.0) + w * b.get('advance', 0.0)
        vadv = dw * (b.get('advance', 0.0) - a.get('advance', 0.0))
        return q, qd, adv, vadv


def make(cfg):
    if cfg.get('type', 'procedural') == 'procedural':
        return Procedural(cfg['keys'])
    raise NotImplementedError('reference type "bvh" is the planned mocap/dispatch path; '
                              'not implemented yet')

# snapped down (standing guillotine, owner 2026-12-04): bent at the hips under the opponent's arm, knees
# soft, head down in line with her trunk, both hands two-on-one on the opponent's forearm at her throat.
# Eyeballed.
POSES['snapped_down_a'] = {**POSES['stand_base'], 'spine_flex': 28, 'chest_flex': 22, 'neck_flex': 6, 'head_flex': -10,
                           'thigh_L_flex': 48, 'shin_L_flex': 36, 'thigh_R_flex': 42, 'shin_R_flex': 30,
                           'foot_L_dorsi': 12, 'foot_R_dorsi': 10,
                           'upper_arm_L_abd': -38, 'upper_arm_L_flex': 55, 'forearm_L_flex': 95, 'hand_L_flex': 30,
                           'upper_arm_R_abd': -40, 'upper_arm_R_flex': 50, 'forearm_R_flex': 100, 'hand_R_flex': 30}
POSES['snapped_down_b'] = {**POSES['snapped_down_a'], 'upper_arm_L_flex': 48, 'forearm_L_flex': 105,
                           'upper_arm_R_flex': 62, 'forearm_R_flex': 90, 'chest_twist': 6, 'neck_twist': -6,
                           'shin_L_flex': 42, 'shin_R_flex': 26}
# knees giving under a standing hold (guillotine, 2026-12-04): knees fold down toward the canvas,
# hips stay bent, feet plantar. The target only shapes the fold; low tone lets gravity do it.
POSES['kneel_sag'] = {'thigh_L_flex': 35, 'shin_L_flex': 115, 'foot_L_dorsi': -25, 'thigh_L_abd': 10,
                      'thigh_R_flex': 30, 'shin_R_flex': 120, 'foot_R_dorsi': -28, 'thigh_R_abd': 8}
# toppling sideways off the ropes (concept D, 2026-12-04): trunk and head fall to her right
POSES['topple_side_R'] = {'spine_lat': -22, 'chest_lat': -16, 'neck_lat': -18, 'spine_flex': 4, 'chest_flex': 6,
                          'neck_flex': 10}
# sitting slumped against the ropes (concept D): thighs together, one knee bent, so the slide down
# does not end in a wide V (d4 render 2026-12-05: feet slid ~1.2 m apart, crotch to camera)
POSES['sit_slump_legs'] = {'thigh_L_flex': 22, 'thigh_L_abd': -4, 'shin_L_flex': 35, 'foot_L_dorsi': -15,
                           'thigh_R_flex': 38, 'thigh_R_abd': -2, 'thigh_R_twist': 10, 'shin_R_flex': 70, 'foot_R_dorsi': -10}
# lying on her right side after the topple (D): trunk and head turned a little face-up so she does
# not roll on over onto her front (d30-d36: chest ~30 deg past side-lying with the stiff left arm)
POSES['side_lie_open'] = {'spine_twist': -20, 'chest_twist': -15, 'neck_twist': -15, 'spine_lat': -10}
# concept F (owner 2026-12-06; flinch and guard 2026-12-06 b: "make the beginning flinch and guard
# more convincing"). All eyeballed.
# flinch: she sees the body shot coming: knees dip, shoulders round, chin down, elbows pull in,
# fists tight to her face
POSES['guard_tight'] = dict(POSES['stance'], **{
    'thigh_L_flex': 34, 'shin_L_flex': 42, 'thigh_R_flex': -2, 'shin_R_flex': 30,
    'spine_flex': 14, 'chest_flex': 12, 'neck_flex': 20,
    'upper_arm_L_abd': -80, 'upper_arm_L_flex': 38, 'forearm_L_flex': 138, 'hand_L_flex': 20,
    'upper_arm_R_abd': -82, 'upper_arm_R_flex': 30, 'forearm_R_flex': 140, 'hand_R_flex': 20})
# the body shot lands: she folds at the waist, hips back, elbows clamp down over her belly
POSES['gut_fold'] = dict(POSES['stance'], **{
    'thigh_L_flex': 42, 'shin_L_flex': 44, 'thigh_R_flex': 6, 'shin_R_flex': 34,
    'spine_flex': 28, 'chest_flex': 16, 'neck_flex': 6,
    'upper_arm_L_abd': -48, 'upper_arm_L_flex': 12, 'forearm_L_flex': 100,
    'upper_arm_R_abd': -42, 'upper_arm_R_flex': 6, 'forearm_R_flex': 108})
# she tries to bring the guard back up: hands only reach her chest when the hook lands
POSES['guard_recover'] = dict(POSES['stance'], **{
    'thigh_L_flex': 36, 'shin_L_flex': 40, 'thigh_R_flex': 0, 'shin_R_flex': 30,
    'spine_flex': 18, 'chest_flex': 10, 'neck_flex': 8,
    'upper_arm_L_abd': -62, 'upper_arm_L_flex': 32, 'forearm_L_flex': 118,
    'upper_arm_R_abd': -58, 'upper_arm_R_flex': 24, 'forearm_R_flex': 122})
# stunned in her guard (owner 2026-12-06 b: "both arms outstretched"): both arms push straight out in
# front at shoulder height from the guard, a little uneven, wrists flexed. Measured (fprobe 2026-12-06):
# with the arm ~80 deg forward the held abduction sits ~+46 deg above this target, and the hand gap
# only goes 0.14 -> 0.25 m from +40 to -40; -36 keeps the hands ~a fist apart, not pressed together
POSES['guard_outstretched'] = {'upper_arm_L_abd': -36, 'upper_arm_L_flex': 84, 'forearm_L_flex': 14, 'hand_L_flex': 35,
                               'upper_arm_L_twist': 10,
                               'upper_arm_R_abd': -40, 'upper_arm_R_flex': 78, 'forearm_R_flex': 22, 'hand_R_flex': 40,
                               'upper_arm_R_twist': 14}
# hook 2: the same, higher and straighter
POSES['guard_outstretched_high'] = {'upper_arm_L_abd': -34, 'upper_arm_L_flex': 98, 'forearm_L_flex': 6, 'hand_L_flex': 55,
                                    'upper_arm_L_twist': 20,
                                    'upper_arm_R_abd': -37, 'upper_arm_R_flex': 92, 'forearm_R_flex': 10, 'hand_R_flex': 58,
                                    'upper_arm_R_twist': 22}
# head impact, maximum: both arms locked straight, wrists hard flexed. Flex 82/76, not 96/90
# (2026-12-07): lying supine at ~100 deg shoulder flex the two arms converge to an apex over her
# face, the hand hulls met (wrists 7.5 cm apart) and the rendered fists, bulkier than the flat-hand
# hulls, interpenetrated; the fade then dropped her left hand across her right forearm. At 82/76
# (measured in the sim): arms still vertical, fists ~31 cm apart, the fade lowers them to her sides.
# Abduction does not separate them at this flex: it turns into rotation about the arm's own axis.
POSES['guard_outstretched_max'] = {'upper_arm_L_abd': -32, 'upper_arm_L_flex': 82, 'forearm_L_flex': 0, 'hand_L_flex': 72,
                                   'upper_arm_L_twist': 32,
                                   'upper_arm_R_abd': -35, 'upper_arm_R_flex': 76, 'forearm_R_flex': 4, 'hand_R_flex': 70,
                                   'upper_arm_R_twist': 30}
# Freya (owner 2026-12-16 "asymmetric arm angles. arms locked straight at climax, slightly
# overextended. add shoulder roll"): the climax arms uneven - left higher and nearer the midline,
# right lower and wider - elbows driven a few degrees past straight (joint stop -6), and the
# upper arms rolled inward ~50 deg (the forward shoulder roll the owner kept on 2026-11-18,
# 'arms_forward_straight_roll'). Values by eye; the 82/76 apex limit (fists meeting over her face
# when supine) is respected by keeping the higher arm's partner low
POSES['guard_outstretched_lock'] = {'upper_arm_L_abd': -26, 'upper_arm_L_flex': 88, 'forearm_L_flex': -6, 'hand_L_flex': 72,
                                    'upper_arm_L_twist': 54,
                                    'upper_arm_R_abd': -42, 'upper_arm_R_flex': 66, 'forearm_R_flex': -4, 'hand_R_flex': 62,
                                    'upper_arm_R_twist': 44}
# hook 2 on Freya: the same high reach, more uneven than guard_outstretched_high
POSES['guard_outstretched_high_asym'] = {'upper_arm_L_abd': -30, 'upper_arm_L_flex': 100, 'forearm_L_flex': 4, 'hand_L_flex': 55,
                                         'upper_arm_L_twist': 30,
                                         'upper_arm_R_abd': -42, 'upper_arm_R_flex': 80, 'forearm_R_flex': 14, 'hand_R_flex': 50,
                                         'upper_arm_R_twist': 26}
# F after hook 1 (owner 2026-12-06 c: "stands up too robotically after the first hit; slight
# asymmetry"): she does not snap to attention - knees stay soft and uneven, the trunk keeps some of
# the fold and leans toward her right (the hook's side), head tilted and turned the same way;
# the left arm (hit side) is higher and straighter than the right
POSES['stunned_legs'] = {'thigh_L_flex': 8, 'shin_L_flex': 12, 'foot_L_dorsi': 2, 'thigh_L_abd': 6,
                         'thigh_R_flex': 3, 'shin_R_flex': 18, 'foot_R_dorsi': 6, 'thigh_R_abd': 8}
POSES['stunned_trunk'] = {'spine_flex': 10, 'chest_flex': 6, 'spine_lat': -4, 'chest_lat': -3, 'chest_twist': -6}
POSES['stunned_neck'] = {'neck_flex': 8, 'neck_lat': -14, 'neck_twist': -10}
POSES['guard_outstretched_asym'] = {'upper_arm_L_abd': -36, 'upper_arm_L_flex': 88, 'forearm_L_flex': 10, 'hand_L_flex': 35,
                                    'upper_arm_L_twist': 10,
                                    'upper_arm_R_abd': -30, 'upper_arm_R_flex': 64, 'forearm_R_flex': 40, 'hand_R_flex': 45,
                                    'upper_arm_R_twist': 18}
# scissoring (owner 2026-12-06 d "legs scissor"; 2026-12-07 "ankles cross and legs scissor slightly:
# an angle differential between the two, like a half open pair of scissors"). Her left leg lifts
# over her right and crosses at the ankle, then settles onto it; the legs stay ~18 deg apart.
# Measured in the sim (2026-12-07): with both legs at the same height the shins meet side by side
# (axes 7.6 cm apart) and the ankles cannot cross; below ~14 deg of left hip flex the shin does not
# clear, above it -30 deg of adduction swings the whole leg 0.4 m across. Left adduction is only -6
# once it is over. Needs the thigh pair excluded in the take (inner thighs compress; the axes come
# to <= 1.5 cm inside contact spacing); shin and foot contacts stay so the ankles rest on each other.
POSES['extensor_legs_scissor'] = {'thigh_L_flex': 15, 'shin_L_flex': 8, 'foot_L_dorsi': -45, 'thigh_L_abd': -6, 'thigh_L_twist': 12, 'foot_L_inv': 12,
                                  'thigh_R_flex': -6, 'shin_R_flex': 4, 'foot_R_dorsi': -42, 'thigh_R_abd': -16, 'thigh_R_twist': 10, 'foot_R_inv': 12}
# 0.35 s later the crossed leg settles onto the right shin (ankles crossed +4..5 cm, ~18 deg between
# the legs); the lift-over itself peaks at 0.48 m for ~0.7 s (critic foot_high, accepted: it is the cross)
POSES['extensor_legs_scissor_rest'] = dict(POSES['extensor_legs_scissor'], thigh_L_flex=-4, thigh_L_abd=-8)

# cage KO (2026-12-19, reference stills via the anitool channel, rules R1-R8). Eyeballed.
# arms let go and drift out from the body (R5): loose, elbows soft, hands away from the hips
POSES['arms_flare_limp'] = {'upper_arm_L_abd': -48, 'upper_arm_L_flex': 14, 'forearm_L_flex': 28, 'hand_L_flex': 20,
                            'upper_arm_R_abd': -42, 'upper_arm_R_flex': 8, 'forearm_R_flex': 36, 'hand_R_flex': 25}
# knee-dominant buckle (R2): knees fold deep, hips go down and back, shins stay near upright so
# the feet stay flat and barely slide; lead (left) leg deeper
POSES['buckle_down_back'] = {'thigh_L_flex': 88, 'shin_L_flex': 100, 'foot_L_dorsi': 14, 'thigh_L_abd': 8,
                             'thigh_R_flex': 70, 'shin_R_flex': 80, 'foot_R_dorsi': 10, 'thigh_R_abd': 10}
# hunched forward and to her right after the hook from her left (R1 impact still)
POSES['hunch_side'] = {'spine_flex': 16, 'chest_flex': 14, 'spine_lat': -8, 'chest_lat': -6,
                       'neck_flex': 30, 'head_flex': 10, 'neck_lat': -12, 'neck_twist': -14}
# passive legs once she rolls back (R7): knees bent, feet relaxed and pointed, nothing braced
POSES['legs_loose_bent'] = {'thigh_L_flex': 40, 'shin_L_flex': 55, 'foot_L_dorsi': -30, 'thigh_L_abd': 10,
                            'thigh_R_flex': 30, 'shin_R_flex': 45, 'foot_R_dorsi': -28, 'thigh_R_abd': 12}
# shoulders round and lean to her right but the lower back stays over the hips, so the weight
# stays back toward the fence (the full hunch_side trunk pitched her forward off her feet)
POSES['hunch_side_light'] = {'spine_flex': -2, 'chest_flex': 6, 'spine_lat': -6, 'chest_lat': -4}
# stylized cage KO (owner 2026-12-19 "falls a bit too fast, stylize it"): a first knee dip she
# half catches before the full buckle; lead (left) knee deeper. Eyeballed.
POSES['knees_dip_catch'] = {'thigh_L_flex': 40, 'shin_L_flex': 58, 'foot_L_dorsi': 14, 'thigh_L_abd': 8,
                            'thigh_R_flex': 22, 'shin_R_flex': 44, 'foot_R_dorsi': 12, 'thigh_R_abd': 10}
# head-kick cage KO (2026-12-27, K1): her own right going out with her back near the fence: the
# cross's arm and trunk turn, but the trunk upright and the weight on the rear leg (the full cross
# leaned her forward off the fence in the sim). Eyeballed.
POSES['cross_upright'] = dict(POSES['cross'], **{'spine_flex': 2, 'chest_flex': 0, 'thigh_L_flex': 30,
                                                 'shin_L_flex': 30, 'thigh_R_flex': -4, 'shin_R_flex': 22})
# K5: both bent knees fall to her right (right hip opens out, left thigh crosses in), which tips the
# pelvis so she rolls down onto her right side along the fence base. Eyeballed.
POSES['knees_drop_R'] = {'thigh_L_flex': 55, 'thigh_L_abd': -25, 'shin_L_flex': 80, 'foot_L_dorsi': -25,
                         'thigh_R_flex': 45, 'thigh_R_abd': 40, 'shin_R_flex': 70, 'foot_R_dorsi': -25}
# K4: the fall-side arm drops down and a little forward, elbow nearly straight, so the hand meets
# the mat as she sits; the other arm stays loose. At 225 deg to the fence she rolls onto her LEFT
# side (fence side), so the left hand goes down. Eyeballed.
POSES['arm_L_to_mat'] = {'upper_arm_L_abd': -55, 'upper_arm_L_flex': 25, 'forearm_L_flex': 12, 'hand_L_flex': -20,
                         'upper_arm_R_abd': -48, 'upper_arm_R_flex': 14, 'forearm_R_flex': 28, 'hand_R_flex': 20}
# K5 end state (2026-12-27): knees bent and kept together, both fallen to her left (fence side); the
# loose open-legged pose (legs_loose_bent) splayed the knees toward the camera once she was on her
# back. Eyeballed.
POSES['knees_together_L'] = {'thigh_L_flex': 50, 'thigh_L_abd': -6, 'shin_L_flex': 75, 'foot_L_dorsi': -25,
                             'thigh_R_flex': 50, 'thigh_R_abd': -6, 'shin_R_flex': 80, 'foot_R_dorsi': -25}
# arms loose and out to the sides, hands away from the hips (arms_flare_limp left her right hand
# resting on her waistband once she was on her back). Eyeballed.
POSES['arms_out_limp'] = {'upper_arm_L_abd': -20, 'upper_arm_L_flex': 20, 'forearm_L_flex': 30, 'hand_L_flex': 20,
                          'upper_arm_R_abd': 5, 'upper_arm_R_flex': 30, 'forearm_R_flex': 25, 'hand_R_flex': 25}
# Head-kick posture (2026-12-29, owner's cage clip): she tips to her LEFT as she sits. Trunk bends to
# her left without curling forward; the left knee folds deeper than the right, so the left hip drops
# first; the left arm hangs straight and out so the hand meets the mat, then the elbow gives.
POSES['tip_side_L'] = {'spine_lat': 22, 'chest_lat': 16, 'neck_lat': 14, 'spine_flex': -6, 'chest_flex': -4,
                       'neck_flex': 4}
POSES['sit_left_legs'] = {'thigh_L_flex': 95, 'shin_L_flex': 115, 'foot_L_dorsi': 10, 'thigh_L_abd': 14,
                          'thigh_R_flex': 60, 'shin_R_flex': 65, 'foot_R_dorsi': 8, 'thigh_R_abd': -6}
POSES['arm_L_reach_mat'] = {'upper_arm_L_abd': -35, 'upper_arm_L_flex': 5, 'forearm_L_flex': 14, 'hand_L_flex': -20,
                            'upper_arm_R_abd': -50, 'upper_arm_R_flex': 20, 'forearm_R_flex': 50, 'hand_R_flex': 20}
POSES['arm_L_folds'] = {'upper_arm_L_abd': 10, 'upper_arm_L_flex': 30, 'forearm_L_flex': 95, 'hand_L_flex': 20,
                        'upper_arm_R_abd': -62, 'upper_arm_R_flex': 30, 'forearm_R_flex': 75, 'hand_R_flex': 15}
# rest on her left side: left arm out, right arm across the belly, right knee bent and raised
POSES['side_rest_L'] = {'upper_arm_L_abd': 5, 'upper_arm_L_flex': 50, 'forearm_L_flex': 25, 'hand_L_flex': 15,
                        'upper_arm_R_abd': -65, 'upper_arm_R_flex': 30, 'forearm_R_flex': 80, 'hand_R_flex': 15}
POSES['side_rest_L_legs'] = {'thigh_L_flex': 25, 'shin_L_flex': 45, 'foot_L_dorsi': -25, 'thigh_L_abd': 0,
                             'thigh_R_flex': 60, 'shin_R_flex': 85, 'foot_R_dorsi': -20, 'thigh_R_abd': 0}
# both bent knees fall to her LEFT (left hip opens out, right thigh crosses in): takes the planted
# left foot away, so the pelvis rolls onto the left hip instead of squatting on it
POSES['knees_drop_L'] = {'thigh_L_flex': 45, 'thigh_L_abd': 40, 'shin_L_flex': 95, 'foot_L_dorsi': -25,
                         'thigh_R_flex': 55, 'thigh_R_abd': -25, 'shin_R_flex': 70, 'foot_R_dorsi': -10}
# Standing KO (2026-12-27, owner's boxing clip): out on her feet, folded at the hips and waist with
# the hips shifted back over the feet, knees nearly straight, head hanging. Eyeballed from the clip.
POSES['fold_stand'] = {'thigh_L_flex': 42, 'shin_L_flex': 10, 'foot_L_dorsi': -12, 'thigh_L_abd': 6,
                       'thigh_R_flex': 14, 'shin_R_flex': 14, 'foot_R_dorsi': 18, 'thigh_R_abd': 8,
                       'spine_flex': 24, 'chest_flex': 15, 'neck_flex': 32, 'head_flex': 12,
                       'upper_arm_L_abd': -70, 'upper_arm_L_flex': 45, 'forearm_L_flex': 20,
                       'upper_arm_R_abd': -72, 'upper_arm_R_flex': 45, 'forearm_R_flex': 16}
# ... and partly risen again just before the legs go (the clip's trunk comes up a little)
POSES['fold_stand_half'] = dict(POSES['fold_stand'], **{'thigh_L_flex': 34, 'thigh_R_flex': 6,
                                                        'spine_flex': 18, 'chest_flex': 11})
# T4 (owner 2026-12-28 "she teeters down"): legs keep a slight, uneven bend while she tips back over
# her heels, toes lifting; no knee fold. Eyeballed from the clip.
POSES['teeter_over_legs'] = {'thigh_L_flex': 42, 'shin_L_flex': 14, 'foot_L_dorsi': 14, 'thigh_L_abd': 4,
                             'thigh_R_flex': 26, 'shin_R_flex': 26, 'foot_R_dorsi': 14, 'thigh_R_abd': 6}
# arms fall away from the body as she lands (hands stay out of her lap), and the brief stiffening
# after the follow-up: elbows nearly locked, arms raised out to the sides, uneven. Eyeballed.
POSES['arms_fall_wide'] = {'upper_arm_L_abd': 0, 'upper_arm_L_flex': 5, 'forearm_L_flex': 15,
                           'upper_arm_R_abd': 5, 'upper_arm_R_flex': 5, 'forearm_R_flex': 30}
POSES['arms_wide_stiff'] = {'upper_arm_L_abd': -8, 'upper_arm_L_flex': 38, 'forearm_L_flex': 4,
                            'upper_arm_R_abd': 6, 'upper_arm_R_flex': 48, 'forearm_R_flex': 6}
# S5: legs slid out nearly straight and close together, one arm out to the side, the other bent up
# beside the head, hands away from the hips. Eyeballed from the clip's lying shot.
POSES['supine_settle'] = {'thigh_L_flex': 6, 'shin_L_flex': 10, 'foot_L_dorsi': -20, 'thigh_L_abd': -8,
                          'thigh_R_flex': 10, 'shin_R_flex': 18, 'foot_R_dorsi': -20, 'thigh_R_abd': -8,
                          'upper_arm_L_abd': 0, 'upper_arm_L_flex': 5, 'forearm_L_flex': 15,
                          'upper_arm_R_abd': 15, 'upper_arm_R_flex': 25, 'forearm_R_flex': 70}
