import 'dart:convert';
import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;

const apiBase = String.fromEnvironment(
  'TTUSA_API_BASE',
  defaultValue: 'https://techtalentusa.com',
);
const navy = Color(0xFF102746);
const ink = Color(0xFF172B45);
const muted = Color(0xFF64748B);
const line = Color(0xFFE5EBF2);

void main() {\n  WidgetsFlutterBinding.ensureInitialized();\n  runApp(const TechTalentUSAApp());\n}

class TechTalentUSAApp extends StatelessWidget {
  const TechTalentUSAApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Tech Talent USA',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        colorScheme: ColorScheme.fromSeed(seedColor: navy, primary: navy),
        scaffoldBackgroundColor: const Color(0xFFF7F9FC),
        appBarTheme: const AppBarTheme(
          backgroundColor: Colors.white,
          foregroundColor: ink,
          elevation: 0,
          centerTitle: false,
        ),
        cardTheme: CardThemeData(
          color: Colors.white,
          elevation: 0,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
            side: const BorderSide(color: line),
          ),
        ),
        inputDecorationTheme: InputDecorationTheme(
          filled: true,
          fillColor: const Color(0xFFF8FAFC),
          border: OutlineInputBorder(
            borderRadius: BorderRadius.circular(12),
            borderSide: const BorderSide(color: line),
          ),
          enabledBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(12),
            borderSide: const BorderSide(color: line),
          ),
        ),
      ),
      home: const AppShell(),
    );
  }
}

class Api {
  static final storage = Platform.isMacOS\n      ? const FlutterSecureStorage(\n          mOptions: MacOsOptions(usesDataProtectionKeychain: false),\n        )\n      : const FlutterSecureStorage();
  static Future<String?> get token => storage.read(key: 'ttusa_recruiter_token');

  static Map<String, String> headers({String? bearer}) => {
        'Accept': 'application/json',
        if (bearer != null) 'Authorization': 'Bearer $bearer',
      };

  static Future<dynamic> get(String path, {String? bearer}) async {
    final response = await http.get(
      Uri.parse('$apiBase$path'),
      headers: headers(bearer: bearer),
    );
    return _decode(response);
  }

  static Future<dynamic> postJson(String path, Map<String, dynamic> body,
      {String? bearer}) async {
    final response = await http.post(
      Uri.parse('$apiBase$path'),
      headers: {
        ...headers(bearer: bearer),
        'Content-Type': 'application/json',
      },
      body: jsonEncode(body),
    );
    return _decode(response);
  }

  static Future<dynamic> upload(String path, PlatformFile file,
      {String? bearer, Map<String, String> fields = {}}) async {
    final request = http.MultipartRequest('POST', Uri.parse('$apiBase$path'));
    request.headers.addAll(headers(bearer: bearer));
    request.fields.addAll(fields);
    if (file.path != null) {
      request.files.add(await http.MultipartFile.fromPath('resume_file', file.path!));
    } else if (file.bytes != null) {
      request.files.add(http.MultipartFile.fromBytes('resume_file', file.bytes!,
          filename: file.name));
    }
    final streamed = await request.send();
    return _decode(await http.Response.fromStream(streamed));
  }

  static dynamic _decode(http.Response response) {
    dynamic body;
    try {
      body = jsonDecode(response.body);
    } catch (_) {
      body = response.body;
    }
    if (response.statusCode < 200 || response.statusCode >= 300) {
      final message = body is Map
          ? (body['detail'] ?? body['message'] ?? 'Request failed')
          : 'Request failed (${response.statusCode})';
      throw Exception(message);
    }
    return body;
  }
}

class AppShell extends StatefulWidget {
  const AppShell({super.key});

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  int selected = 0;
  bool recruiterMode = false;
  String? recruiterToken;

  @override
  void initState() {
    super.initState();
    _restoreSession();
  }

  Future<void> _restoreSession() async {
    final value = await Api.token;
    if (mounted) setState(() { recruiterToken = value; recruiterMode = value != null; });
  }

  void _onLogin(String token) {
    setState(() {
      recruiterToken = token;
      recruiterMode = true;
      selected = 0;
    });
  }

  Future<void> _logout() async {
    try {
      if (recruiterToken != null) {
        await Api.postJson('/api/v1/recruitment/logout', {},
            bearer: recruiterToken);
      }
    } catch (_) {}
    await Api.storage.delete(key: 'ttusa_recruiter_token');
    if (mounted) {
      setState(() {
        recruiterToken = null;
        recruiterMode = false;
        selected = 0;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final pages = recruiterMode
        ? <Widget>[
            RecruiterJobsPage(token: recruiterToken!),
            RecruiterApplicantsPage(token: recruiterToken!),
            ResumeIntelligencePage(token: recruiterToken!),
          ]
        : <Widget>[
            const CandidateJobsPage(),
            const CandidateProfilePage(),
            RecruiterLoginPage(onLogin: _onLogin),
          ];
    final labels = recruiterMode
        ? const ['Jobs', 'Applicants', 'Resume Intelligence']
        : const ['Find Jobs', 'For Candidates', 'Recruiter'];
    final icons = recruiterMode
        ? const [Icons.work_outline, Icons.people_outline, Icons.document_scanner_outlined]
        : const [Icons.search, Icons.person_outline, Icons.admin_panel_settings_outlined];

    return LayoutBuilder(builder: (context, constraints) {
      final wide = constraints.maxWidth >= 850;
      return Scaffold(
        appBar: AppBar(
          title: const Text('TECH TALENT USA',
              style: TextStyle(fontWeight: FontWeight.w800, letterSpacing: 1)),
          actions: [
            if (recruiterMode)
              TextButton.icon(
                onPressed: _logout,
                icon: const Icon(Icons.logout),
                label: const Text('Sign out'),
              )
            else
              TextButton(
                onPressed: () => setState(() {
                  selected = 2;
                }),
                child: const Text('Recruiter sign in'),
              ),
            const SizedBox(width: 12),
          ],
        ),
        body: Row(children: [
          if (wide)
            NavigationRail(
              selectedIndex: selected,
              onDestinationSelected: (value) => setState(() => selected = value),
              labelType: NavigationRailLabelType.all,
              destinations: [
                for (var i = 0; i < labels.length; i++)
                  NavigationRailDestination(
                    icon: Icon(icons[i]),
                    label: Text(labels[i]),
                  ),
              ],
            ),
          Expanded(child: IndexedStack(index: selected, children: pages)),
        ]),
        bottomNavigationBar: wide
            ? null
            : NavigationBar(
                selectedIndex: selected,
                onDestinationSelected: (value) => setState(() => selected = value),
                destinations: [
                  for (var i = 0; i < labels.length; i++)
                    NavigationDestination(icon: Icon(icons[i]), label: labels[i]),
                ],
              ),
      );
    });
  }
}

class PageFrame extends StatelessWidget {
  const PageFrame({super.key, required this.title, required this.subtitle, required this.child});
  final String title;
  final String subtitle;
  final Widget child;

  @override
  Widget build(BuildContext context) => Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 1050),
          child: ListView(
            padding: const EdgeInsets.all(24),
            children: [
              Text(title, style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                  color: ink, fontWeight: FontWeight.w800)),
              const SizedBox(height: 8),
              Text(subtitle, style: const TextStyle(color: muted, height: 1.5)),
              const SizedBox(height: 24),
              child,
            ],
          ),
        ),
      );
}

class CandidateJobsPage extends StatefulWidget {
  const CandidateJobsPage({super.key});
  @override
  State<CandidateJobsPage> createState() => _CandidateJobsPageState();
}

class _CandidateJobsPageState extends State<CandidateJobsPage> {
  late Future<dynamic> jobs = Api.get('/api/v1/recruitment/jobs');

  @override
  Widget build(BuildContext context) => PageFrame(
        title: 'Find your next opportunity',
        subtitle: 'Explore technology roles and apply directly with Tech Talent USA.',
        child: FutureBuilder(
          future: jobs,
          builder: (context, snapshot) {
            if (snapshot.connectionState == ConnectionState.waiting) {
              return const Center(child: CircularProgressIndicator());
            }
            if (snapshot.hasError) {
              return ErrorPanel(message: snapshot.error.toString(), retry: () {
                setState(() => jobs = Api.get('/api/v1/recruitment/jobs'));
              });
            }
            final data = snapshot.data;
            final items = data is List ? data : (data is Map ? (data['jobs'] ?? []) : []);
            if (items is! List || items.isEmpty) {
              return const EmptyPanel(message: 'No published opportunities are available right now.');
            }
            return Column(children: [
              for (final item in items.whereType<Map>())
                JobCard(job: Map<String, dynamic>.from(item)),
            ]);
          },
        ),
      );
}

class JobCard extends StatelessWidget {
  const JobCard({super.key, required this.job});
  final Map<String, dynamic> job;

  @override
  Widget build(BuildContext context) {
    final title = job['title']?.toString() ?? 'Technology opportunity';
    final location = job['location']?.toString() ?? 'Location not specified';
    final id = job['id'] ?? job['job_id'];
    return Card(
      margin: const EdgeInsets.only(bottom: 14),
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700, color: ink)),
          const SizedBox(height: 8),
          Row(children: [
            const Icon(Icons.location_on_outlined, size: 17, color: muted),
            const SizedBox(width: 5),
            Expanded(child: Text(location, style: const TextStyle(color: muted))),
          ]),
          if ((job['employment_type'] ?? '').toString().isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(job['employment_type'].toString(),
                  style: const TextStyle(color: muted, fontSize: 12)),
            ),
          const SizedBox(height: 14),
          Align(
            alignment: Alignment.centerRight,
            child: FilledButton(
              onPressed: id == null
                  ? null
                  : () => Navigator.of(context).push(MaterialPageRoute(
                        builder: (_) => ApplyPage(job: job),
                      )),
              child: const Text('View & apply'),
            ),
          ),
        ]),
      ),
    );
  }
}

class ApplyPage extends StatefulWidget {
  const ApplyPage({super.key, required this.job});
  final Map<String, dynamic> job;
  @override
  State<ApplyPage> createState() => _ApplyPageState();
}

class _ApplyPageState extends State<ApplyPage> {
  final form = GlobalKey<FormState>();
  final name = TextEditingController();
  final email = TextEditingController();
  final phone = TextEditingController();
  PlatformFile? resume;
  bool consent = false;
  bool busy = false;
  String message = '';

  Future<void> chooseResume() async {
    final result = await FilePicker.platform.pickFiles(
      type: FileType.custom, allowedExtensions: ['pdf', 'docx'], withData: true,
    );
    if (result != null && mounted) setState(() => resume = result.files.single);
  }

  Future<void> submit() async {
    if (!form.currentState!.validate() || !consent || resume == null) {
      setState(() => message = 'Complete all fields, attach your resume, and provide consent.');
      return;
    }
    setState(() { busy = true; message = ''; });
    try {
      final id = widget.job['id'] ?? widget.job['job_id'];
      final request = http.MultipartRequest(
        'POST', Uri.parse('$apiBase/api/v1/recruitment/jobs/$id/applications'));
      request.fields.addAll({
        'name': name.text.trim(), 'email': email.text.trim(),
        'phone': phone.text.trim(), 'consent': 'true',
      });
      if (resume!.path != null) {
        request.files.add(await http.MultipartFile.fromPath('resume', resume!.path!));
      } else {
        request.files.add(http.MultipartFile.fromBytes('resume', resume!.bytes!, filename: resume!.name));
      }
      final response = await request.send();
      Api._decode(await http.Response.fromStream(response));
      if (mounted) setState(() => message = 'Application submitted successfully. Thank you!');
    } catch (e) {
      if (mounted) setState(() => message = e.toString());
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  void dispose() { name.dispose(); email.dispose(); phone.dispose(); super.dispose(); }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Apply for opportunity')),
    body: PageFrame(
      title: widget.job['title']?.toString() ?? 'Apply',
      subtitle: widget.job['location']?.toString() ?? '',
      child: Card(child: Padding(
        padding: const EdgeInsets.all(20),
        child: Form(key: form, child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          TextFormField(controller: name, decoration: const InputDecoration(labelText: 'Full name'), validator: (v) => (v == null || v.trim().length < 2) ? 'Enter your name' : null),
          const SizedBox(height: 12),
          TextFormField(controller: email, decoration: const InputDecoration(labelText: 'Email'), validator: (v) => (v == null || !v.contains('@')) ? 'Enter a valid email' : null),
          const SizedBox(height: 12),
          TextFormField(controller: phone, decoration: const InputDecoration(labelText: 'Phone')),
          const SizedBox(height: 16),
          OutlinedButton.icon(onPressed: chooseResume, icon: const Icon(Icons.upload_file), label: Text(resume?.name ?? 'Choose PDF or DOCX resume')),
          CheckboxListTile(value: consent, onChanged: (v) => setState(() => consent = v ?? false), contentPadding: EdgeInsets.zero, title: const Text('I consent to Tech Talent USA processing my resume for this application.')),
          if (message.isNotEmpty) Text(message, style: const TextStyle(color: muted)),
          const SizedBox(height: 12),
          FilledButton(onPressed: busy ? null : submit, child: busy ? const CircularProgressIndicator() : const Text('Submit application')),
        ])),
      )),
    ),
  );
}

class CandidateInfoPage extends StatelessWidget {
  const CandidateInfoPage({super.key});
  @override
  Widget build(BuildContext context) => const PageFrame(
    title: 'Your career, connected',
    subtitle: 'Create your candidate profile and let our recruiting team understand your experience and career goals.',
    child: Card(child: Padding(padding: EdgeInsets.all(22), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Icon(Icons.person_search_outlined, size: 40, color: navy),
      SizedBox(height: 12),
      Text('Candidate profile registration', style: TextStyle(fontSize: 19, fontWeight: FontWeight.w700)),
      SizedBox(height: 8),
      Text('For the first release, use the existing secure profile submission page on the website. Native profile registration will be connected to the same intake API after its request contract is finalized.'),
    ]))),
  );
}


class CandidateProfilePage extends StatefulWidget {
  const CandidateProfilePage({super.key});
  @override
  State<CandidateProfilePage> createState() => _CandidateProfilePageState();
}

class _CandidateProfilePageState extends State<CandidateProfilePage> {
  final form = GlobalKey<FormState>();
  final name = TextEditingController();
  final email = TextEditingController();
  final phone = TextEditingController();
  final whatsapp = TextEditingController();
  final experience = TextEditingController();
  final location = TextEditingController();
  final skills = TextEditingController();
  final message = TextEditingController();
  PlatformFile? resume;
  bool consent = false;
  bool busy = false;
  String feedback = '';

  Future<void> chooseResume() async {
    final result = await FilePicker.platform.pickFiles(
      type: FileType.custom, allowedExtensions: ['pdf', 'docx'], withData: true,
    );
    if (result != null && mounted) setState(() => resume = result.files.single);
  }

  Future<void> submit() async {
    if (!form.currentState!.validate() || !consent) {
      setState(() => feedback = 'Please complete the required fields and confirm the privacy consent.');
      return;
    }
    setState(() { busy = true; feedback = ''; });
    try {
      final request = http.MultipartRequest('POST', Uri.parse('$apiBase/api/enquiries'));
      request.fields.addAll({
        'name': name.text.trim(), 'email': email.text.trim(),
        'phone': phone.text.trim(), 'whatsapp_number': whatsapp.text.trim(),
        'experience': experience.text.trim(), 'location': location.text.trim(),
        'skills': skills.text.trim(), 'message': message.text.trim(),
        'consent': 'true',
      });
      if (resume != null) {
        request.files.add(resume!.path != null
          ? await http.MultipartFile.fromPath('resume', resume!.path!)
          : http.MultipartFile.fromBytes('resume', resume!.bytes!, filename: resume!.name));
      }
      final response = await request.send();
      Api._decode(await http.Response.fromStream(response));
      if (mounted) setState(() => feedback = 'Profile submitted successfully. Thank you!');
    } catch (e) {
      if (mounted) setState(() => feedback = e.toString());
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  void dispose() {
    name.dispose(); email.dispose(); phone.dispose(); whatsapp.dispose();
    experience.dispose(); location.dispose(); skills.dispose(); message.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => PageFrame(
    title: 'Submit your profile',
    subtitle: 'Share your experience and career interests with the Tech Talent USA recruiting team.',
    child: Card(child: Padding(padding: const EdgeInsets.all(20), child: Form(
      key: form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        TextFormField(controller: name, decoration: const InputDecoration(labelText: 'Full name *'), validator: (v) => (v == null || v.trim().length < 2) ? 'Enter your full name' : null),
        const SizedBox(height: 12),
        TextFormField(controller: email, keyboardType: TextInputType.emailAddress, decoration: const InputDecoration(labelText: 'Email *'), validator: (v) => (v == null || !v.contains('@')) ? 'Enter a valid email' : null),
        const SizedBox(height: 12),
        TextFormField(controller: phone, keyboardType: TextInputType.phone, decoration: const InputDecoration(labelText: 'Phone *'), validator: (v) => (v == null || v.trim().length < 7) ? 'Enter a valid phone number' : null),
        const SizedBox(height: 12),
        TextFormField(controller: whatsapp, decoration: const InputDecoration(labelText: 'WhatsApp number')),
        const SizedBox(height: 12),
        TextFormField(controller: experience, decoration: const InputDecoration(labelText: 'Experience (e.g. 4 years)')),
        const SizedBox(height: 12),
        TextFormField(controller: location, decoration: const InputDecoration(labelText: 'Current location')),
        const SizedBox(height: 12),
        TextFormField(controller: skills, minLines: 2, maxLines: 4, decoration: const InputDecoration(labelText: 'Skills *'), validator: (v) => (v == null || v.trim().length < 2) ? 'Add your skills' : null),
        const SizedBox(height: 12),
        TextFormField(controller: message, minLines: 2, maxLines: 4, decoration: const InputDecoration(labelText: 'Career goals / additional information')),
        const SizedBox(height: 14),
        OutlinedButton.icon(onPressed: chooseResume, icon: const Icon(Icons.upload_file), label: Text(resume?.name ?? 'Attach resume (optional PDF/DOCX)')),
        CheckboxListTile(value: consent, onChanged: (v) => setState(() => consent = v ?? false), contentPadding: EdgeInsets.zero, title: const Text('I consent to Tech Talent USA processing my profile information.')),
        if (feedback.isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 12), child: Text(feedback, style: const TextStyle(color: muted))),
        SizedBox(width: double.infinity, child: FilledButton(onPressed: busy ? null : submit, child: busy ? const CircularProgressIndicator() : const Text('Submit profile'))),
      ]),
    ))),
  );
}

class RecruiterLoginPage extends StatefulWidget {
  const RecruiterLoginPage({super.key, required this.onLogin});
  final ValueChanged<String> onLogin;
  @override
  State<RecruiterLoginPage> createState() => _RecruiterLoginPageState();
}

class _RecruiterLoginPageState extends State<RecruiterLoginPage> {
  final email = TextEditingController();
  final password = TextEditingController();
  bool busy = false;
  String message = '';

  Future<void> login() async {
    setState(() { busy = true; message = ''; });
    try {
      final data = await Api.postJson('/api/v1/recruitment/login', {
        'email': email.text.trim(), 'password': password.text,
      });
      final token = data['access_token'] as String;
      await Api.storage.write(key: 'ttusa_recruiter_token', value: token);
      widget.onLogin(token);
    } catch (e) {
      setState(() => message = e.toString());
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  void dispose() { email.dispose(); password.dispose(); super.dispose(); }

  @override
  Widget build(BuildContext context) => PageFrame(
    title: 'Recruiter workspace',
    subtitle: 'Secure access to job requirements, applicants and Resume Intelligence.',
    child: Card(child: Padding(padding: const EdgeInsets.all(20), child: Column(children: [
      TextField(controller: email, keyboardType: TextInputType.emailAddress, decoration: const InputDecoration(labelText: 'Email')),
      const SizedBox(height: 12),
      TextField(controller: password, obscureText: true, decoration: const InputDecoration(labelText: 'Password')),
      const SizedBox(height: 14),
      if (message.isNotEmpty) Text(message, style: const TextStyle(color: Colors.red)),
      SizedBox(width: double.infinity, child: FilledButton(onPressed: busy ? null : login, child: busy ? const CircularProgressIndicator() : const Text('Sign in'))),
    ]))),
  );
}

class RecruiterJobsPage extends StatefulWidget {
  const RecruiterJobsPage({super.key, required this.token});
  final String token;
  @override
  State<RecruiterJobsPage> createState() => _RecruiterJobsPageState();
}

class _RecruiterJobsPageState extends State<RecruiterJobsPage> {
  late Future<dynamic> jobs = Api.get('/api/v1/recruitment/recruiter/jobs', bearer: widget.token);
  @override
  Widget build(BuildContext context) => PageFrame(
    title: 'Job requirements',
    subtitle: 'Manage the requirements connected to the Tech Talent USA production workspace.',
    child: FutureBuilder(future: jobs, builder: (context, snapshot) {
      if (snapshot.connectionState == ConnectionState.waiting) return const Center(child: CircularProgressIndicator());
      if (snapshot.hasError) return ErrorPanel(message: snapshot.error.toString(), retry: () => setState(() => jobs = Api.get('/api/v1/recruitment/recruiter/jobs', bearer: widget.token)));
      final data = snapshot.data;
      final items = data is List ? data : (data is Map ? (data['jobs'] ?? []) : []);
      if (items is! List || items.isEmpty) return const EmptyPanel(message: 'No job requirements found.');
      return Column(children: [for (final item in items.whereType<Map>()) JobCard(job: Map<String,dynamic>.from(item))]);
    }),
  );
}

class RecruiterApplicantsPage extends StatefulWidget {
  const RecruiterApplicantsPage({super.key, required this.token});
  final String token;
  @override
  State<RecruiterApplicantsPage> createState() => _RecruiterApplicantsPageState();
}

class _RecruiterApplicantsPageState extends State<RecruiterApplicantsPage> {
  late Future<dynamic> applications = Api.get('/api/v1/recruitment/recruiter/applications', bearer: widget.token);
  @override
  Widget build(BuildContext context) => PageFrame(
    title: 'Candidate submissions',
    subtitle: 'Review incoming applications. Matching scores are advisory and must not be used for automatic rejection.',
    child: FutureBuilder(future: applications, builder: (context, snapshot) {
      if (snapshot.connectionState == ConnectionState.waiting) return const Center(child: CircularProgressIndicator());
      if (snapshot.hasError) return ErrorPanel(message: snapshot.error.toString(), retry: () => setState(() => applications = Api.get('/api/v1/recruitment/recruiter/applications', bearer: widget.token)));
      final data = snapshot.data;
      final items = data is List ? data : (data is Map ? (data['applications'] ?? []) : []);
      if (items is! List || items.isEmpty) return const EmptyPanel(message: 'No candidate applications found.');
      return Column(children: [for (final item in items.whereType<Map>()) ApplicationCard(item: Map<String,dynamic>.from(item))]);
    }),
  );
}

class ApplicationCard extends StatelessWidget {
  const ApplicationCard({super.key, required this.item});
  final Map<String,dynamic> item;
  @override
  Widget build(BuildContext context) => Card(
    margin: const EdgeInsets.only(bottom: 12),
    child: ListTile(
      leading: const CircleAvatar(backgroundColor: Color(0xFFEAF1F8), child: Icon(Icons.person_outline, color: navy)),
      title: Text(item['name']?.toString() ?? item['candidate_name']?.toString() ?? 'Candidate'),
      subtitle: Text('${item['email'] ?? ''}\n${item['title'] ?? ''}\nStatus: ${item['status'] ?? 'received'}'),
      isThreeLine: true,
    ),
  );
}

class ResumeIntelligencePage extends StatefulWidget {
  const ResumeIntelligencePage({super.key, required this.token});
  final String token;
  @override
  State<ResumeIntelligencePage> createState() => _ResumeIntelligencePageState();
}

class _ResumeIntelligencePageState extends State<ResumeIntelligencePage> {
  final jd = TextEditingController();
  PlatformFile? resume;
  bool busy = false;
  dynamic result;
  String message = '';

  Future<void> chooseResume() async {
    final picked = await FilePicker.platform.pickFiles(type: FileType.custom, allowedExtensions: ['pdf','docx'], withData: true);
    if (picked != null) setState(() => resume = picked.files.single);
  }

  Future<void> analyze() async {
    if (jd.text.trim().isEmpty || resume == null) {
      setState(() => message = 'Add the job description and choose a candidate resume.');
      return;
    }
    setState(() { busy = true; message = ''; result = null; });
    try {
      final request = http.MultipartRequest('POST', Uri.parse('$apiBase/api/v1/recruitment/resume-intelligence/analyze'));
      request.headers.addAll(Api.headers(bearer: widget.token));
      request.fields['jd_text'] = jd.text;
      request.fields['required_skills'] = '';
      request.files.add(resume!.path != null
        ? await http.MultipartFile.fromPath('resume_file', resume!.path!)
        : http.MultipartFile.fromBytes('resume_file', resume!.bytes!, filename: resume!.name));
      final response = await request.send();
      result = Api._decode(await http.Response.fromStream(response));
    } catch (e) {
      message = e.toString();
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  void dispose() { jd.dispose(); super.dispose(); }

  @override
  Widget build(BuildContext context) => PageFrame(
    title: 'Resume Intelligence',
    subtitle: 'Analyze one candidate resume against a job description using the production matching service.',
    child: Card(child: Padding(padding: const EdgeInsets.all(20), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      TextField(controller: jd, minLines: 5, maxLines: 9, decoration: const InputDecoration(labelText: 'Job description', alignLabelWithHint: true)),
      const SizedBox(height: 14),
      OutlinedButton.icon(onPressed: chooseResume, icon: const Icon(Icons.upload_file), label: Text(resume?.name ?? 'Choose candidate resume (PDF/DOCX)')),
      const SizedBox(height: 14),
      FilledButton(onPressed: busy ? null : analyze, child: busy ? const CircularProgressIndicator() : const Text('Analyze resume')),
      if (message.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 12), child: Text(message, style: const TextStyle(color: muted))),
      if (result != null) Padding(padding: const EdgeInsets.only(top: 18), child: SelectableText(const JsonEncoder.withIndent('  ').convert(result))),
    ]))),
  );
}

class ErrorPanel extends StatelessWidget {
  const ErrorPanel({super.key, required this.message, required this.retry});
  final String message;
  final VoidCallback retry;
  @override
  Widget build(BuildContext context) => Card(child: Padding(padding: const EdgeInsets.all(20), child: Column(children: [
    const Icon(Icons.cloud_off_outlined, size: 34, color: muted),
    const SizedBox(height: 8),
    Text(message, style: const TextStyle(color: muted)),
    const SizedBox(height: 12),
    OutlinedButton(onPressed: retry, child: const Text('Try again')),
  ])));
}

class EmptyPanel extends StatelessWidget {
  const EmptyPanel({super.key, required this.message});
  final String message;
  @override
  Widget build(BuildContext context) => Card(child: Padding(padding: const EdgeInsets.all(24), child: Center(child: Text(message, style: const TextStyle(color: muted)))));
}
